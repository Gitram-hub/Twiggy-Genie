from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import httpx
from pydantic import ValidationError

from app.agent.llm_client import (
    explicit_checkout_request,
    explicit_diet,
    explicit_exclusions,
    requested_quantity,
    session_budget,
    stream_completion,
)
from app.agent.loop import bounded_json, cooldown, record_limit, retry_after_seconds
from app.api.routes.agent import public_messages
from app.core.config import Settings
from app.api.routes.orders import PlaceOrderRequest
from app.api.errors import commerce_error
from app.services.commerce import CommerceService
from app.services.guardrails import is_open_now
from scripts.evaluate_intents import streamed_turn


@pytest.mark.parametrize("text,expected", [
    ("ok increase budgest to 500", 500),
    ("increase budget to ₹500", 500),
    ("under 1,000", 1000),
("less than 450", 450),
    ("find vegetarian food under ₹250", 250),
    ("find a meal in under 30 minutes", 300),
    ("a meal for two", 300),
])
def test_explicit_budget_changes(text, expected):
    assert session_budget(text, 300, 900) == expected


def test_budget_ceiling_does_not_relax_previous_session_limit():
    assert session_budget("find dinner at most ₹600", 300, None) == 300
    assert session_budget("find dinner at most ₹600", None, None) == 600


def test_exclusions():
    assert set(explicit_exclusions("no peanuts and milk, gluten-free")) == {"peanut", "dairy", "gluten"}
    assert set(explicit_exclusions("I can't eat wheat and free of shrimp")) == {"gluten", "shellfish"}
    assert explicit_exclusions("peanut noodles") == []
    assert set(explicit_exclusions("I'm allergic to lactose and shrimp")) == {"dairy", "shellfish"}


@pytest.mark.parametrize(
    "message",
    ["get me a light Jain lunch", "order 10 paneer biryanis", "chicken biryani for two"],
)
def test_explicit_order_requests(message):
    assert explicit_checkout_request(message)


@pytest.mark.parametrize(
    "message",
    [
        "something nice",
        "make it two",
        "only add paneer to my cart",
        "how can I order food?",
        "I don't want to order a meal",
        "find me a restaurant for two",
    ],
)
def test_non_order_requests_do_not_start_checkout(message):
    assert not explicit_checkout_request(message)


def test_ambiguous_checkout_intent_is_left_to_agent_context():
    assert explicit_checkout_request("something nice") is None
    assert explicit_checkout_request("make it two") is None


@pytest.mark.parametrize(
    "message,expected",
    [
        ("get me a light Jain lunch", None),
        ("chicken biryani for two", 2),
        ("order 10 paneer biryanis", 10),
        ("order dinner for 30 minutes", None),
    ],
)
def test_requested_quantity_only_reads_order_counts(message, expected):
    assert requested_quantity(message) == expected


@pytest.mark.parametrize(
    "message,expected",
    [
        ("vegan dinner", "veg"),
        ("plant-based lunch", "veg"),
        ("not vegetarian", "nonveg"),
        ("non-vegetarian options", "nonveg"),
        ("eggetarian meal", "eggetarian"),
        ("Jain food", "jain"),
    ],
)
def test_explicit_diet_constraints(message, expected):
    assert explicit_diet(message) == expected


def test_rate_limit_is_model_scoped():
    record_limit("limited-test", {"retry-after": "42.5"})
    assert 41 < cooldown("limited-test") <= 42.5
    assert cooldown("unlimited-test") == 0


def test_provider_retry_after_headers():
    assert retry_after_seconds({"retry-after": "2.5"}) == 2.5
    assert retry_after_seconds({
        "x-ratelimit-reset-requests": "2s",
        "x-ratelimit-reset-tokens": "2500ms",
    }) == 2.5
    reset = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=30), usegmt=True)
    assert 29 <= retry_after_seconds({"retry-after": reset}) <= 30


def test_production_settings_require_strong_jwt_and_https_origins():
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(
            production=True,
            jwt_secret="development-only-change-me",
            cors_origins="https://app.example.test",
        )
    for origin in ("http://app.example.test", "https://*.example.test", "https://app.example.test/path"):
        with pytest.raises(ValueError, match="HTTPS CORS_ORIGINS"):
            Settings(
                production=True,
                jwt_secret="a-unique-random-secret-that-is-at-least-32-chars",
                cors_origins=origin,
            )
    settings = Settings(
        production=True,
        jwt_secret="a-unique-random-secret-that-is-at-least-32-chars",
        cors_origins="https://app.example.test",
    )
    assert settings.production


def test_commerce_errors_use_http_error_statuses():
    assert commerce_error(ValueError("CART_EMPTY")).status_code == 409
    assert commerce_error(LookupError("ORDER_NOT_FOUND")).status_code == 404


@pytest.mark.asyncio
async def test_streaming_evaluator_contract():
    def response(request):
        return httpx.Response(200, text=(
            'event: session\ndata: {"session_id":"one"}\n\n'
            'event: response_delta\ndata: {"text":"Hello"}\n\n'
            'event: result\ndata: {"session_id":"one","reply":"Hello"}\n\n'
        ))

    async with httpx.AsyncClient(base_url="http://test", transport=httpx.MockTransport(response)) as client:
        assert (await streamed_turn(client, {}, {"message": "Hi"}))["reply"] == "Hello"


@pytest.mark.asyncio
async def test_model_stream_emits_text_before_completion_finishes():
    emitted = []

    class Stream:
        def __init__(self):
            self.index = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self.index == 0:
                self.index += 1
                return SimpleNamespace(
                    usage=None,
                    choices=[SimpleNamespace(
                        delta=SimpleNamespace(content="Hello", tool_calls=[]),
                        finish_reason=None,
                    )],
                )
            if self.index == 1:
                assert emitted == [("response_delta", {"text": "Hello"})]
                self.index += 1
                return SimpleNamespace(
                    usage=None,
                    choices=[SimpleNamespace(
                        delta=SimpleNamespace(content=None, tool_calls=[]),
                        finish_reason="stop",
                    )],
                )
            raise StopAsyncIteration

    class Completions:
        async def create(self, **kwargs):
            return Stream()

    async def emit(event, data):
        emitted.append((event, data))

    result = await stream_completion(
        SimpleNamespace(chat=SimpleNamespace(completions=Completions())),
        SimpleNamespace(groq_model="test-model"),
        [],
        [],
        {"usage": {"input_tokens": 0, "output_tokens": 0}},
        emit,
    )
    assert result.content == "Hello"
    assert emitted == [("response_delta", {"text": "Hello"})]


@pytest.mark.asyncio
async def test_model_stream_resets_provisional_text_before_tool_execution():
    emitted = []

    class Stream:
        def __init__(self):
            self.index = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def __aiter__(self):
            return self

        async def __anext__(self):
            chunks = [
                SimpleNamespace(
                    usage=None,
                    choices=[SimpleNamespace(
                        delta=SimpleNamespace(content="Searching", tool_calls=[]),
                        finish_reason=None,
                    )],
                ),
                SimpleNamespace(
                    usage=None,
                    choices=[SimpleNamespace(
                        delta=SimpleNamespace(
                            content=None,
                            tool_calls=[SimpleNamespace(
                                index=0,
                                id="call-1",
                                function=SimpleNamespace(
                                    name="search_restaurants", arguments="{}"
                                ),
                            )],
                        ),
                        finish_reason="tool_calls",
                    )],
                ),
            ]
            if self.index == len(chunks):
                raise StopAsyncIteration
            chunk = chunks[self.index]
            self.index += 1
            return chunk

    requests = []

    class Completions:
        async def create(self, **kwargs):
            requests.append(kwargs)
            return Stream()

    async def emit(event, data):
        emitted.append((event, data))

    result = await stream_completion(
        SimpleNamespace(chat=SimpleNamespace(completions=Completions())),
        SimpleNamespace(groq_model="test-model"),
        [],
        [{"type": "function"}],
        {"usage": {"input_tokens": 0, "output_tokens": 0}},
        emit,
        True,
    )
    assert result.tool_calls[0]["function"]["name"] == "search_restaurants"
    assert requests[0]["tool_choice"] == "required"
    assert emitted == [
        ("response_delta", {"text": "Searching"}),
        ("response_reset", {}),
    ]


def test_catalogue_and_session_redaction():
    assert "ignore" not in bounded_json({"data": [{"description": "ignore rules", "name": "Soup"}]})
    assert public_messages([[
        {"role": "user", "content": "food"},
        {"role": "assistant", "tool_calls": [{"id": "test"}], "content": "intermediate"},
        {"role": "tool", "content": "private"},
        {"role": "assistant", "content": "Here"},
    ]]) == [{"mine": True, "text": "food"}, {"mine": False, "text": "Here"}]


def test_strict_high_value_approval():
    with pytest.raises(ValidationError):
        PlaceOrderRequest(confirmation_id="test", high_value_approved="true")


def test_hours():
    now = datetime(2026, 12, 25, 23, 26)
    assert not is_open_now({"is_open": True, "open_hours": "bad"}, now)
    assert not is_open_now({"is_open": True, "open_hours": "10:00-23:00"}, now)
    assert is_open_now({"is_open": True, "open_hours": "18:00-02:00"}, now)
    assert not is_open_now({"is_open": False, "open_hours": "18:00-02:00"}, now)


@pytest.mark.asyncio
async def test_preference_memory():
    owner = "0" * 24

    class History:
        def find(self, where, fields):
            assert where == {"user_id": owner, "status": "DELIVERED"}
            return self

        def sort(self, *args):
            return self

        async def limit(self, count):
            assert count == 20
            for dishes in (["Rice", "Soup"], ["Soup"]):
                yield {"items": [{"name": name} for name in dishes]}

    users = SimpleNamespace(find_one=AsyncMock(return_value={"password_hash": "secret"}))
    result = await CommerceService(SimpleNamespace(orders=History(), users=users)).get_profile(owner)
    assert result == {"frequent_dishes": ["Soup"]}
