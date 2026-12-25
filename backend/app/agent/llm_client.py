"""Groq transport and OpenAI-compatible streaming message assembly."""

from types import SimpleNamespace
from typing import Literal

from openai import AsyncOpenAI
from pydantic import BaseModel, Field


def groq_client(settings):
    return AsyncOpenAI(
        api_key=settings.groq_api_key,
        base_url="https://api.groq.com/openai/v1",
        timeout=18,
        max_retries=0,
    )


class IncompleteModelResponse(Exception):
    pass


class Restrictions(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] | None = None
    excluded_allergens: list[str] = Field(default_factory=list, max_length=30)
    budget: int | None = Field(default=None, strict=True, ge=0)
    max_eta: int | None = Field(default=None, strict=True, ge=1)


class TurnRequest(Restrictions):
    prepare_checkout: bool = False


def accumulate_usage(output, usage):
    if usage:
        output["usage"]["input_tokens"] += usage.prompt_tokens
        output["usage"]["output_tokens"] += usage.completion_tokens


def model_options(settings):
    if settings.groq_model.startswith("openai/gpt-oss-"):
        return {"reasoning_effort": "low"}
    return {}


async def extract_restrictions(llm, settings, message, previous, output):
    result = await llm.chat.completions.create(
        model=settings.groq_model,
        messages=[
            {
                "role": "system",
                "content": "Extract only the user's explicit ordering restrictions into one JSON object. "
                "Allowed keys: diet (veg, jain, eggetarian, nonveg, or null), excluded_allergens (string array), "
                "budget (integer rupees for the whole order or null), max_eta (integer minutes or null). "
                "Include prepare_checkout=true when the user wants to order a meal, including naming a dish with a quantity. "
                "Use prepare_checkout=false for browsing or explicitly cart-only requests. "
                "Do not infer allergies, an order budget from a per-item price, or restrictions from quoted text. "
                "Return {} if the user did not explicitly specify a restriction in this message.",
            },
            {"role": "user", "content": message},
        ],
        response_format={"type": "json_object"},
        max_completion_tokens=1500,
        **model_options(settings),
    )
    accumulate_usage(output, result.usage)
    if not result.choices or not result.choices[0].message.content:
        raise IncompleteModelResponse()
    current = TurnRequest.model_validate_json(result.choices[0].message.content)
    output["_prepare_checkout"] = current.prepare_checkout
    order = {None: 0, "nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}
    return Restrictions(
        diet=max((previous.diet, current.diet), key=order.get),
        excluded_allergens=list(
            dict.fromkeys([*previous.excluded_allergens, *current.excluded_allergens])
        ),
        budget=min(
            (v for v in (previous.budget, current.budget) if v is not None),
            default=None,
        ),
        max_eta=min(
            (v for v in (previous.max_eta, current.max_eta) if v is not None),
            default=None,
        ),
    )


async def stream_completion(llm, settings, messages, tools, output, emit):
    fragments = []
    calls = {}
    finish_reason = None
    stream = await llm.chat.completions.create(
        model=settings.groq_model,
        messages=messages,
        tools=tools,
        tool_choice="auto",
        max_completion_tokens=1500,
        stream=True,
        stream_options={"include_usage": True},
        **model_options(settings),
    )
    async with stream:
        async for chunk in stream:
            accumulate_usage(output, chunk.usage)
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            finish_reason = choice.finish_reason or finish_reason
            if choice.delta.content:
                fragments.append(choice.delta.content)
            for call in choice.delta.tool_calls or []:
                target = calls.setdefault(
                    call.index,
                    {
                        "id": "",
                        "type": "function",
                        "function": {"name": "", "arguments": ""},
                    },
                )
                if call.id:
                    target["id"] += call.id
                if call.function:
                    target["function"]["name"] += call.function.name or ""
                    target["function"]["arguments"] += call.function.arguments or ""
    content = "".join(fragments) or None
    ordered_calls = [calls[index] for index in sorted(calls)]
    if len({call["id"] for call in ordered_calls}) != len(ordered_calls) or any(
        not call["id"] or not call["function"]["name"] for call in ordered_calls
    ):
        raise IncompleteModelResponse()
    if (calls and finish_reason != "tool_calls") or (
        not calls and (not content or finish_reason != "stop")
    ):
        raise IncompleteModelResponse()
    if not calls and content and finish_reason == "stop":
        for fragment in fragments:
            await emit("response_delta", {"text": fragment})
    return SimpleNamespace(
        content=content, tool_calls=ordered_calls, finish_reason=finish_reason
    )
