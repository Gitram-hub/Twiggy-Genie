"""Groq transport and OpenAI-compatible streaming message assembly."""

import re
from types import SimpleNamespace
from typing import Literal

from openai import AsyncOpenAI
from pydantic import BaseModel, Field

from app.services.guardrails import normalize_allergen


def groq_client(settings):
    return AsyncOpenAI(
        api_key=settings.groq_api_key,
        base_url="https://api.groq.com/openai/v1",
        timeout=settings.groq_timeout_seconds,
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


def explicit_exclusions(message):
    """Additive fallback for common, unambiguous catalogue exclusions."""
    term = (
        r"(?:peanuts?|groundnuts?|tree[ _-]?nuts?|dairy|milk|lactose|"
        r"soy(?:beans?)?|gluten|wheat|eggs?|shellfish|shrimp|prawns?|"
        r"fish|sesame|mustard)"
    )
    text = message.casefold()
    phrases = re.findall(
        rf"\b(?:no|without|avoid|allergic to|intolerant to|sensitive to|can't eat|cannot eat|exclude)\s+({term}(?:(?:,\s*|\s+and\s+|\s+or\s+){term})*)\b",
        text,
    )
    values = re.findall(rf"\b({term})[- ]free\b|\bfree of\s+({term})\b", text)
    values = [value for match in values for value in match if value]
    for phrase in phrases:
        values.extend(re.findall(term, phrase))
    return [normalize_allergen(value) for value in values]


def session_budget(message, previous, extracted):
    # A higher limit needs an explicit amount, not an inferred relaxation.
    match = re.fullmatch(
        r"(?:ok(?:ay)?[, ]+)?(?:(?:increase|raise|change|set)\s+(?:my\s+|the\s+)?budges?t\s+to|"
        r"under|below|less than|up to|budget(?: is)?)"
        r"\s*(?:₹|rs\.?|inr)?\s*(\d{1,9}(?:,\d{3}){0,2})\s*(?:rupees|inr)?[.!]?",
        message.strip(), re.I,
    )
    if match:
        return int(match[1].replace(",", ""))
    cap = re.search(
        r"\b(?:budget(?: of)?|under|below|less than|at most|no more than|not over|up to|within)"
        r"\s*(?:₹|rs\.?|inr)?\s*(\d{1,9}(?:,\d{3}){0,2})\b"
        r"(?!\s*(?:min|minutes?|hour|hours?|km|per|each|person|serving|item))",
                    message, re.I)
    stated = int(cap[1].replace(",", "")) if cap else None
    return min((v for v in (previous, extracted, stated) if v is not None), default=None)


def explicit_checkout_request(message):
    text = message.casefold().strip()
    if re.search(
        r"\b(?:don't|do not|never|not)\s+(?:(?:want|need|plan|intend)\s+to\s+)?"
        r"(?:place|make|submit|confirm|order|buy|purchase)\b",
        text,
    ):
        return False
    if re.search(
        r"\b(?:how|where)\s+(?:do|can|should)\s+(?:i|we|you)\s+order\b|\bhow\s+to\s+order\b",
        text,
    ):
        return False
    if re.search(r"\b(?:just|only)\s+(?:add|put)\b|\bonly\s+add\b", text):
        return False
    explicit_order = re.search(
        r"\b(?:place|submit)\s+(?:an?\s+)?order\b|\b(?:order|buy|purchase|checkout)\s+"
        r"(?:me|us|a|an|the|some|something|anything|food|meal|from|one|two|\d+)\b",
        text,
    )
    if explicit_order:
        return True
    if re.search(r"\b(?:get|bring|send|deliver)\s+(?:me|us)\b", text) and not re.search(
        r"\b(?:options|ideas|suggestions|recommendations|restaurants?|dishes|menus)\b",
        text,
    ):
        return True
    if re.search(
        r"\b(?:show|suggest|recommend|browse|list|find)\s+(?:me\s+)?"
        r"(?:some\s+)?(?:options|restaurants?|dishes|menus|ideas|suggestions)\b",
        text,
    ) or re.search(r"\b(?:show|suggest|recommend|browse|list|find)\b", text):
        return False
    quantity = re.search(r"\bfor\s+(?:one|two|three|four|five|\d+)\b", text)
    if quantity and not re.search(
        r"\b(?:table|restaurant|people|persons?|servings?|portions?)\s*$",
        text[:quantity.start()],
    ):
        return True
    return None


def requested_quantity(message):
    numbers = {
        "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
        "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
        "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
        "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
        "nineteen": 19, "twenty": 20,
    }
    quantity = r"(?:\d{1,2}|" + "|".join(numbers) + r")"
    match = re.search(
        rf"\b(?:for|qty|quantity(?:\s+of)?|order|add|buy|purchase)\s+"
        rf"(?:me\s+|us\s+|a\s+|an\s+)?({quantity})\b"
        r"(?!\s*(?:minutes?|mins?|hours?|people|persons?|servings?|portions?))",
        message,
        re.I,
    )
    if not match:
        return None
    value = match[1].casefold()
    return numbers.get(value, int(value) if value.isdigit() else None)


def accumulate_usage(output, usage):
    if usage:
        output["usage"]["input_tokens"] += usage.prompt_tokens
        output["usage"]["output_tokens"] += usage.completion_tokens


def model_options(settings):
    if settings.groq_model.startswith("openai/gpt-oss-"):
        return {"reasoning_effort": "low"}
    return {}


def explicit_diet(message):
    if re.search(r"\bjain\b", message, re.I):
        return "jain"
    if re.search(r"\beggetarian\b", message, re.I):
        return "eggetarian"
    if re.search(r"\bnon[- ]?vegetarian\b|\bnon[- ]?veg\b", message, re.I):
        return "nonveg"
    if re.search(r"\bnot\s+(?:a\s+)?vegetarian\b", message, re.I):
        return "nonveg"
    if re.search(
        r"\b(?:vegan|plant[ -]?based|vegetarian|veg)\b|\bno meat\b|\bmeat[- ]free\b",
        message,
        re.I,
    ):
        return "veg"
    return None


async def extract_restrictions(llm, settings, message, previous, output):
    result = await llm.chat.completions.create(
        model=settings.groq_model,
        messages=[
            {
                "role": "system",
                "content": "Extract only the user's explicit ordering restrictions into one JSON object. "
                "Allowed keys: diet (veg, jain, eggetarian, nonveg, or null), excluded_allergens (string array), "
                "budget (integer rupees for the whole order or null), max_eta (integer minutes or null). "
                "Include prepare_checkout=true for delegated meals, explicit orders and naming a dish with a quantity. "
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
    checkout_intent = explicit_checkout_request(message)
    output["_prepare_checkout"] = (
        current.prepare_checkout if checkout_intent is None else checkout_intent
    )
    order = {None: 0, "nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}
    user_diet = explicit_diet(message)
    allergens = list(dict.fromkeys(
        [*previous.excluded_allergens, *current.excluded_allergens, *explicit_exclusions(message)]
    ))
    if len(allergens) > 30:
        raise ValueError("Too many restrictions")
    return Restrictions(
        diet=max((previous.diet, current.diet, user_diet), key=order.get),
        excluded_allergens=allergens,
        budget=session_budget(message, previous.budget, current.budget),
        max_eta=min(
            (v for v in (previous.max_eta, current.max_eta) if v is not None),
            default=None,
        ),
    )


async def stream_completion(
    llm, settings, messages, tools, output, emit, required_tool=False
):
    fragments = []
    calls = {}
    finish_reason = None
    stream = await llm.chat.completions.create(
        model=settings.groq_model,
        messages=messages,
        **(
            {
                "tools": tools,
                "tool_choice": "required" if required_tool else "auto",
            }
            if tools
            else {}
        ),
        max_completion_tokens=1500,
        stream=True,
        stream_options={"include_usage": True},
        **model_options(settings),
    )
    try:
        async with stream:
            async for chunk in stream:
                accumulate_usage(output, chunk.usage)
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                finish_reason = choice.finish_reason or finish_reason
                if choice.delta.content:
                    fragments.append(choice.delta.content)
                    await emit("response_delta", {"text": choice.delta.content})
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
    except Exception:
        if fragments:
            await emit("response_reset", {})
        raise
    content = "".join(fragments) or None
    ordered_calls = [calls[index] for index in sorted(calls)]
    if len({call["id"] for call in ordered_calls}) != len(ordered_calls) or any(
        not call["id"] or not call["function"]["name"] for call in ordered_calls
    ):
        raise IncompleteModelResponse()
    if (calls and finish_reason != "tool_calls") or (
        not calls and (not content or finish_reason != "stop")
    ):
        if fragments:
            await emit("response_reset", {})
        raise IncompleteModelResponse()
    if calls and fragments:
        await emit("response_reset", {})
    return SimpleNamespace(
        fragments=fragments,
        content=content, tool_calls=ordered_calls, finish_reason=finish_reason
    )
