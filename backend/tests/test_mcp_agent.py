import asyncio
from datetime import datetime, timedelta, timezone
import socket

import httpx
import jwt
import pytest
import uvicorn

from app.agent.loop import approval, connect_mcp, discover, unpack_result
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
            async with asyncio.timeout(10):
                while not server.started:
                    await asyncio.sleep(0.01)
                ids = ("000000000000000000000001", "000000000000000000000002")
                for user_id in ids:
                    async with connect_mcp(f"Bearer {create_access_token(user_id)}", settings) as session:
                        tools, validators = await discover(session)
                        assert len(tools) == 13
                        assert validators["add_to_cart"].is_valid({"dish_id": "D0001", "quantity": 2})
                        assert not validators["add_to_cart"].is_valid({"dish_id": "D0001", "quantity": True})
                        assert not validators["add_to_cart"].is_valid({"dish_id": "D0001", "user_id": ids[1]})
                        assert unpack_result(await session.call_tool("view_cart"))["data"]["items"] == [
                            {"item_id": user_id}
                        ]
                now = datetime.now(timezone.utc)
                expired = jwt.encode(
                    {"sub": ids[0], "iat": now - timedelta(minutes=2), "exp": now - timedelta(minutes=1)},
                    settings.jwt_secret, algorithm=settings.jwt_algorithm,
                )
                for header, code in (
                    ("", "MISSING_BEARER_TOKEN"),
                    ("Bearer invalid", "INVALID_BEARER_TOKEN"),
                    (f"Bearer {expired}", "INVALID_BEARER_TOKEN"),
                ):
                    async with connect_mcp(header, settings) as session:
                        assert unpack_result(await session.call_tool("view_cart"))["error"]["code"] == code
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

@pytest.mark.asyncio
async def test_model_tool_selection_and_execution_policy(monkeypatch):
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    from app.agent import loop
    from app.agent.tool_schema import ToolSchema

    def call(call_id, name, arguments):
        return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}

    calls = [
        call("one", "place_order", '{"confirmation_id":"guessed"}'),
        call("two", "add_to_cart", '{"dish_id":"D0001","quantity":"2"}'),
        call("three", "made_up", "{}"),
        call("four", "add_to_cart", '{"dish_id":"D0001","quantity":2,"budget":9999}'),
        call("five", "add_to_cart", '{"budget":9999,"quantity":2,"dish_id":"D0001"}'),
    ]
    completions = iter([
        SimpleNamespace(tool_calls=calls, finish_reason="tool_calls", content=None),
        SimpleNamespace(tool_calls=[], finish_reason="stop", content="Added two items."),
    ])
    executed = []
    streamed = []

    class Session:
        async def call_tool(self, name, arguments):
            executed.append((name, arguments))
            return SimpleNamespace(isError=False, structuredContent={"ok": True, "data": {"items": [], "total": 0}})

    @asynccontextmanager
    async def connect(*args, **kwargs):
        yield Session()

    async def discovery(session):
        string = {"type": "string"}
        integer = {"type": "integer"}
        return [], {
            "place_order": ToolSchema({"type": "object", "properties": {"confirmation_id": string}}),
            "add_to_cart": ToolSchema({"type": "object", "properties": {
                "dish_id": string, "quantity": integer, "budget": integer,
            }}),
        }

    async def extraction(*args):
        return loop.Restrictions(budget=300)

    async def completion(llm, settings, messages, *args):
        result = next(completions)
        if result.finish_reason == "stop":
            results = [item for item in messages if item["role"] == "tool"]
            assert [item["tool_call_id"] for item in results] == ["one", "two", "three", "four", "five"]
        return result

    async def emit(event, data):
        streamed.append(event)

    async def save(*args):
        pass

    monkeypatch.setattr(loop, "connect_mcp", connect)
    monkeypatch.setattr(loop, "AsyncOpenAI", connect)
    monkeypatch.setattr(loop, "discover", discovery)
    monkeypatch.setattr(loop, "extract_restrictions", extraction)
    monkeypatch.setattr(loop, "stream_completion", completion)
    output, turns, pending, restrictions = await loop.run_agent("Add two", "Bearer test", {}, emit, save)
    assert executed == [("add_to_cart", {"dish_id": "D0001", "quantity": 2, "budget": 300})]
    assert [entry.get("code") for entry in output["tool_trace"]] == [
        "EXPLICIT_APPROVAL_REQUIRED", "INVALID_TOOL_ARGUMENTS", "UNKNOWN_TOOL", None, "DUPLICATE_TOOL_CALL",
    ]
    assert turns[0][-1]["content"] == "Added two items."
    assert restrictions["budget"] == 300 and pending is None
    assert streamed.count("tool_started") == 1
