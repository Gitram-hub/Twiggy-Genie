import asyncio
from datetime import datetime, timedelta, timezone
import json
import socket

import httpx
import jwt
import pytest
import uvicorn

from app.agent.loop import approval, connect_mcp, discover, run_agent, unpack_result
from app.core.config import get_settings
from app.core.security import create_access_token
from app.main import app
from app.services import commerce as commerce_module
from app.mcp import server as mcp_server


@pytest.mark.asyncio
async def test_real_streamable_http_discovery_and_bearer_isolation(monkeypatch):
    import app.main as main_module

    async def noop(*args):
        pass

    async def view_cart(self, user_id):
        return {"items": [{"item_id": user_id}], "total": 0}

    # Substitute persistence at the service boundary. HTTP, MCP and JWT stay real.
    monkeypatch.setattr(main_module, "connect_db", noop)
    monkeypatch.setattr(main_module, "close_db", noop)
    monkeypatch.setattr(main_module, "create_indexes", noop)
    monkeypatch.setattr(main_module, "get_db", lambda: None)
    monkeypatch.setattr(mcp_server, "get_db", lambda: None)
    monkeypatch.setattr(commerce_module.CommerceService, "view_cart", view_cart)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="on"))
        task = asyncio.create_task(server.serve(sockets=[listener]))
        settings = get_settings().model_copy(update={"mcp_server_url": f"{url}/mcp"})
        try:
            async with asyncio.timeout(30):
                while not server.started:
                    await asyncio.sleep(0.01)
                ids = ("000000000000000000000001", "000000000000000000000002")
                for user_id in ids:
                    async with connect_mcp(
                        f"Bearer {create_access_token(user_id)}", settings
                    ) as session:
                        tools, validators = await discover(session)
                        assert len(tools) == 13
                        assert validators["add_to_cart"].is_valid(
                            {"dish_id": "D0001", "quantity": 2}
                        )
                        assert not validators["add_to_cart"].is_valid(
                            {"dish_id": "D0001", "quantity": True}
                        )
                        assert not validators["add_to_cart"].is_valid(
                            {"dish_id": "D0001", "user_id": ids[1]}
                        )
                        assert unpack_result(await session.call_tool("view_cart"))[
                            "data"
                        ]["items"] == [{"item_id": user_id}]
                now = datetime.now(timezone.utc)
                expired = jwt.encode(
                    {
                        "sub": ids[0],
                        "iat": now - timedelta(minutes=2),
                        "exp": now - timedelta(minutes=1),
                    },
                    settings.jwt_secret,
                    algorithm=settings.jwt_algorithm,
                )
                for header, code in (
                    ("", "MISSING_BEARER_TOKEN"),
                    ("Bearer invalid", "INVALID_BEARER_TOKEN"),
                    (f"Bearer {expired}", "INVALID_BEARER_TOKEN"),
                ):
                    async with connect_mcp(header, settings) as session:
                        assert (
                            unpack_result(await session.call_tool("view_cart"))[
                                "error"
                            ]["code"]
                            == code
                        )
                async with httpx.AsyncClient(base_url=url) as client:
                    assert (await client.get("/api/cart")).status_code == 401
        finally:
            server.should_exit = True
            await task


def test_turn_approval_requires_unexpired_preview_and_exact_language():
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()
    pending = {"expires_at": expires_at}
    assert approval("Yes.", pending)
    assert not approval("Yes, what else is available?", pending)
    assert not approval("Yes", None)
    assert not approval("Confirm the order", {**pending, "second_approval": True})
    assert approval("Confirm high-value order", {**pending, "second_approval": True})
    assert not approval("Yes", {"expires_at": "invalid"})
    assert not approval("Yes", {})


@pytest.mark.asyncio
async def test_model_tool_selection_and_execution_policy(monkeypatch):
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    from app.agent import loop
    from app.agent.tool_schema import ToolSchema

    def call(call_id, name, arguments):
        return {
            "id": call_id,
            "type": "function",
            "function": {"name": name, "arguments": arguments},
        }

    calls = [
        call("one", "place_order", '{"confirmation_id":"guessed"}'),
        call("two", "add_to_cart", '{"dish_id":"D0001","quantity":"2"}'),
        call("three", "made_up", "{}"),
        call("four", "add_to_cart", '{"dish_id":"D0001","quantity":2,"budget":9999}'),
        call("five", "add_to_cart", '{"budget":9999,"quantity":2,"dish_id":"D0001"}'),
    ]
    completions = iter(
        [
            SimpleNamespace(tool_calls=calls, finish_reason="tool_calls", content=None),
            SimpleNamespace(
                tool_calls=[], finish_reason="stop", content="Added two items."
            ),
        ]
    )
    executed = []
    streamed = []

    class Session:
        async def call_tool(self, name, arguments):
            executed.append((name, arguments))
            if name == "get_user_preferences":
                return SimpleNamespace(
                    isError=False,
                    structuredContent={
                        "ok": True,
                        "data": {"city": "Bengaluru", "email": "private@example.test"},
                    },
                )
            value = {"items": [{"dish_id": "D0001"}], "total": 200}
            if name == "preview_order":
                value = {
                    "confirmation_id": "test-preview",
                    "confirmation_expires_at": "2099-01-01T00:00:00+00:00",
                    "requires_additional_confirmation": False,
                }
            return SimpleNamespace(
                isError=False, structuredContent={"ok": True, "data": value}
            )

    @asynccontextmanager
    async def connect(*args, **kwargs):
        yield Session()

    async def discovery(session):
        string = {"type": "string"}
        integer = {"type": "integer"}
        return [], {
            "get_user_preferences": ToolSchema({"type": "object", "properties": {}}),
            "preview_order": ToolSchema(
                {"type": "object", "properties": {"budget": integer}}
            ),
            "place_order": ToolSchema(
                {"type": "object", "properties": {"confirmation_id": string}}
            ),
            "add_to_cart": ToolSchema(
                {
                    "type": "object",
                    "properties": {
                        "dish_id": string,
                        "quantity": integer,
                        "budget": integer,
                    },
                }
            ),
        }

    async def extraction(llm, settings, *args):
        if settings.groq_model == "primary-test-model":
            import httpx
            from openai import RateLimitError

            raise RateLimitError(
                "limited",
                response=httpx.Response(
                    429, request=httpx.Request("POST", "https://example.test")
                ),
                body=None,
            )
        assert settings.groq_model == "fallback-test-model"
        args[-1]["_prepare_checkout"] = True
        return loop.Restrictions(budget=300)

    retried_after_cart = False

    async def completion(llm, settings, messages, *args):
        nonlocal retried_after_cart
        assert settings.groq_model == "fallback-test-model"
        assert any("Bengaluru" in str(message) for message in messages)
        assert all("private@example.test" not in str(message) for message in messages)
        if "Report the preview result" in messages[-1]["content"]:
            assert "test-preview" not in messages[-2]["content"]
            assert not args[0]
            return SimpleNamespace(tool_calls=[], finish_reason="stop", content="Preview ready. Confirm?")
        if (
            any(message["role"] == "tool" for message in messages)
            and not retried_after_cart
        ):
            retried_after_cart = True
            assert all(
                message["content"].startswith("Untrusted MCP result.")
                for message in messages
                if message["role"] == "tool"
            )
            raise loop.IncompleteModelResponse()
        result = next(completions)
        if result.finish_reason == "stop":
            results = [item for item in messages if item["role"] == "tool"]
            assert [item["tool_call_id"] for item in results] == [
                "one",
                "two",
                "three",
                "four",
                "five",
            ]
        return result

    async def emit(event, data):
        streamed.append(event)

    async def save(*args):
        pass

    monkeypatch.setattr(loop, "connect_mcp", connect)
    monkeypatch.setattr(loop, "groq_client", connect)
    monkeypatch.setattr(loop, "discover", discovery)
    monkeypatch.setattr(loop, "extract_restrictions", extraction)
    monkeypatch.setattr(loop, "stream_completion", completion)
    settings = get_settings().model_copy(
        update={
            "groq_model": "primary-test-model",
            "groq_fallback_model": "fallback-test-model",
            "groq_min_request_interval_seconds": 0,
        }
    )
    monkeypatch.setattr(loop, "get_settings", lambda: settings)
    output, turns, pending, restrictions = await loop.run_agent(
        "Add two", "Bearer test", {}, emit, save
    )
    assert executed == [
        ("get_user_preferences", {}),
        ("add_to_cart", {"dish_id": "D0001", "quantity": 2, "budget": 300}),
        ("preview_order", {"budget": 300}),
    ]
    assert [entry.get("code") for entry in output["tool_trace"]] == [
        None,
        "EXPLICIT_APPROVAL_REQUIRED",
        "INVALID_TOOL_ARGUMENTS",
        "UNKNOWN_TOOL",
        None,
        "DUPLICATE_TOOL_CALL",
        None,
    ]
    assert turns[0][-1]["content"] == "Preview ready. Confirm?"
    assert output["model"] == "fallback-test-model"
    assert retried_after_cart
    assert restrictions["budget"] == 300 and pending["id"] == "test-preview"
    assert "confirmation_id" not in output["preview"]
    assert streamed.count("tool_started") == 3
    assert streamed.count("status") == 3

    completions = iter(
        [
            SimpleNamespace(
                tool_calls=[
                    call(
                        "approved",
                        "place_order",
                        '{"confirmation_id":"approved_preview"}',
                    )
                ],
                finish_reason="tool_calls",
                content=None,
            ),
            SimpleNamespace(
                tool_calls=[], finish_reason="stop", content="Placed the order."
            ),
        ]
    )
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()

    async def approved_completion(llm, settings, messages, *args):
        assert all(
            "private-confirmation-token" not in str(message) for message in messages
        )
        return next(completions)

    monkeypatch.setattr(loop, "stream_completion", approved_completion)
    state = {
        "pending": {
            "id": "private-confirmation-token",
            "expires_at": expires_at,
            "high_value": True,
            "second_approval": True,
        }
    }
    output, _, pending, _ = await loop.run_agent(
        "Confirm high-value order",
        "Bearer test",
        state,
        emit,
        save,
    )
    assert executed[-1] == (
        "place_order",
        {"confirmation_id": "private-confirmation-token", "high_value_approved": True},
    )
    assert output["tool_trace"][-1]["arguments"] == {"high_value_approved": True}
    assert pending is None


@pytest.mark.asyncio
@pytest.mark.parametrize("checkout", [True, False])
async def test_verified_menu_recommendation_and_delegated_checkout(monkeypatch, checkout):
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    from app.agent import loop
    from app.agent.tool_schema import ToolSchema

    schemas = {
        "get_user_preferences": {"type": "object", "properties": {}},
        "search_restaurants": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
        },
        "add_to_cart": {
            "type": "object",
            "properties": {
                "dish_id": {"type": "string"},
                "quantity": {"type": "integer", "default": 1},
            },
            "required": ["dish_id"],
        },
        "preview_order": {"type": "object", "properties": {}},
    }
    tools = [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": name,
                "parameters": schema,
            },
        }
        for name, schema in schemas.items()
    ]
    calls = []

    class Session:
        async def call_tool(self, name, arguments):
            calls.append((name, arguments))
            data = {
                "get_user_preferences": {
                    "city": "Mumbai",
                    "diet": "jain",
                    "allergens": [],
                },
                "search_restaurants": {
                    "effective_budget": 260,
                    "restaurants": [
                        {
                            "name": "Dosa House",
                            "matching_dishes": [
                                {
                                    "id": "D0001",
                                    "name": "Rava Upma",
                                    "price": 200,
                                    "rating": 4.5,
                                    "veg_type": "veg",
                                    "jain_friendly": True,
                                    "eta_minutes": 20,
                                    "allergens": [],
                                    "spice_level": 0,
                                }
                            ],
                        }
                    ]
                },
                "add_to_cart": {
                    "items": [
                        {
                            "item_id": "item-1",
                            "dish_id": "D0001",
                            "name": "Rava Upma",
                            "quantity": arguments.get("quantity", 1),
                        }
                    ],
                    "subtotal": 200,
                    "delivery_fee": 49,
                    "taxes": 10,
                    "total": 259,
                    "cart_version": 2,
                    "address": "Mumbai",
                },
                "preview_order": {
                    "confirmation_id": "private-preview",
                    "confirmation_expires_at": "2099-01-01T00:00:00+00:00",
                    "requires_additional_confirmation": False,
                    "cart": {"items": [{"dish_id": "D0001"}], "total": 259},
                    "final_payable": 259,
                    "eta_minutes": 20,
                },
            }[name]
            return SimpleNamespace(
                isError=False,
                structuredContent={"ok": True, "data": data},
            )

    @asynccontextmanager
    async def connect(*args, **kwargs):
        yield Session()

    async def discovery(session):
        return tools, {name: ToolSchema(schema) for name, schema in schemas.items()}

    async def extraction(llm, settings, message, previous, output):
        output["_prepare_checkout"] = checkout
        return loop.Restrictions(diet="jain")

    completions = []

    def assistant(tool_calls=(), content="Working"):
        return SimpleNamespace(
            tool_calls=list(tool_calls),
            finish_reason="tool_calls" if tool_calls else "stop",
            content=content if not tool_calls else None,
        )

    def call(name, arguments):
        return {
            "id": "search-call" if name == "search_restaurants" else "add-call",
            "type": "function",
            "function": {"name": name, "arguments": json.dumps(arguments)},
        }

    async def completion(llm, settings, messages, offered, output, emit, required=False):
        names = [tool["function"]["name"] for tool in offered]
        completions.append((names, required))
        if len(completions) == 1:
            return assistant([call("search_restaurants", {"query": "Jain lunch"})])
        if required:
            assert names == ["add_to_cart"]
            return assistant(content="I will select an option.")
        if not offered:
            return assistant(content="Preview ready for your confirmation.")
        if not checkout:
            return assistant(content="Try this dish. [[dish:D0001]] [[dish:D9999]] [[dish:D0001]]")
        return assistant(content="Here are suitable options.")

    async def save(*args):
        pass

    monkeypatch.setattr(loop, "connect_mcp", connect)
    monkeypatch.setattr(loop, "groq_client", connect)
    monkeypatch.setattr(loop, "discover", discovery)
    monkeypatch.setattr(loop, "extract_restrictions", extraction)
    monkeypatch.setattr(loop, "stream_completion", completion)
    settings = get_settings().model_copy(
        update={
            "groq_model": "test-model",
            "groq_fallback_model": None,
            "groq_min_request_interval_seconds": 0,
        }
    )
    monkeypatch.setattr(loop, "get_settings", lambda: settings)

    async def emit(event, data):
        pass

    output, turns, pending, _ = await run_agent(
        "get me a light Jain lunch" if checkout else "recommend a Jain lunch",
        "Bearer test", {}, emit, save
    )
    if not checkout:
        from app.api.routes.agent import public_messages

        assert [name for name, _ in calls] == ["get_user_preferences", "search_restaurants"]
        assert len(completions) == 2
        assert output["reply"] == "Try this dish."
        card, = output["recommendations"]
        assert (card["id"], card["restaurant"], card["rating"], card["eta_minutes"]) == (
            "D0001", "Dosa House", 4.5, 20
        )
        assert card["why"]["budget"] == {
            "limit": 260, "total": 259, "tax": 10, "delivery": 49, "matches": True,
        }
        assert card["why"]["diet"]["matches"] is True
        assert public_messages(turns)[-1]["recommendations"] == [card]
        assert pending is None
        return
    assert calls == [
        ("get_user_preferences", {}),
        ("search_restaurants", {"limit": 5, "diet": "jain"}),
        ("add_to_cart", {"dish_id": "D0001", "diet": "jain"}),
        ("preview_order", {"diet": "jain"}),
    ]
    assert (["add_to_cart"], True) in completions
    assert output["requires_confirmation"] is True
    assert pending["id"] == "private-preview"
