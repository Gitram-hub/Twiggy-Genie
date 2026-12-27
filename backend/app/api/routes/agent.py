import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent.loop import ProviderCooldown, exception_types, run_agent
from app.api.dependencies import get_current_user
from app.core.config import get_settings
from app.db.mongodb import get_db

router = APIRouter(tags=["agent"])
logger = logging.getLogger(__name__)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=64)
    stream: bool = False


def public_messages(turns):
    # Do not expose system, tool, or intermediate assistant messages.
    return [
        {
            "mine": entry["role"] == "user",
            "text": entry["content"],
            **({"recommendations": entry["recommendations"]} if entry.get("recommendations") else {}),
        }
        for turn in turns for entry in turn
        if entry.get("role") in {"user", "assistant"} and not entry.get("tool_calls")
        and isinstance(entry.get("content"), str) and entry["content"]
    ]


@router.get("/api/agent/conversations")
async def conversations(user_id: str = Depends(get_current_user)):
    cursor = get_db().conversation_sessions.find(
        {"user_id": user_id}, {"turns": 1, "updated_at": 1}
    ).sort("updated_at", -1).limit(40)
    history = []
    async for row in cursor:
        messages = public_messages(row.get("turns", []))
        if messages:
            history.append({"id": row["_id"], "updated": row["updated_at"], "messages": messages})
    return history


@router.delete("/api/agent/conversations/{session_id}")
async def delete_conversation(session_id: str, user_id: str = Depends(get_current_user)):
    result = await get_db().conversation_sessions.delete_one(
        {"_id": session_id, "user_id": user_id}
    )
    if not result.deleted_count:
        raise HTTPException(404, "Conversation not found")
    return {"deleted": True}


@router.post("/api/agent/chat")
async def chat(
    payload: ChatRequest,
    request: Request,
    user_id: str = Depends(get_current_user),
    authorization: str = Header(default=""),
):
    if not payload.message.strip():
        raise HTTPException(422, "Message is empty")
    if not get_settings().groq_api_key:
        raise HTTPException(503, "Chatbot is unavailable")
    collection = get_db().conversation_sessions
    session_id = payload.session_id or uuid4().hex
    owner = {"_id": session_id, "user_id": user_id}
    now = datetime.now(timezone.utc)
    if not payload.session_id:
        await collection.insert_one({**owner, "created_at": now, "updated_at": now})
    elif not await collection.find_one(owner, {"_id": 1}):
        raise HTTPException(404, "Conversation not found")

    async def execute(emit):
        lock = uuid4().hex
        state = await collection.find_one_and_update(
            {
                **owner,
                "$or": [
                    {"lease": {"$exists": False}},
                    {"lease_until": {"$lte": datetime.now(timezone.utc)}},
                ],
            },
            {
                "$set": {
                    "lease": lock,
                    "updated_at": datetime.now(timezone.utc),
                    "lease_until": datetime.now(timezone.utc)
                    + timedelta(seconds=get_settings().agent_timeout_seconds + 30),
                },
                "$unset": {"pending": ""},
            },
        )
        if state is None:
            raise HTTPException(409, "Conversation already processing a message")

        async def save_progress(turns, restrictions):
            await collection.update_one(
                {**owner, "lease": lock},
                {
                    "$set": {
                        "turns": turns,
                        "restrictions": restrictions,
                        "updated_at": datetime.now(timezone.utc),
                    }
                },
            )

        async def save_preview(pending):
            await collection.update_one(
                {**owner, "lease": lock}, {"$set": {"pending": pending}}
            )

        try:
            output, turns, pending, restrictions = await run_agent(
                payload.message.strip(),
                authorization,
                state,
                emit,
                save_progress,
                save_preview,
            )
            await collection.update_one(
                {**owner, "lease": lock},
                {
                    "$set": {
                        "turns": turns,
                        "pending": pending,
                        "restrictions": restrictions,
                        "updated_at": datetime.now(timezone.utc),
                    }
                },
            )
            return {**output, "session_id": session_id}
        except Exception as exc:
            types = exception_types(exc)
            logger.warning(
                "agent_failed request=%s session=%s error_type=%s",
                request.state.request_id,
                session_id,
                types,
            )
            if isinstance(exc, ProviderCooldown):
                raise HTTPException(
                    429, f"Genie is rate limited. Try again in {exc.seconds} seconds.",
                    headers={"Retry-After": str(exc.seconds)},
                ) from exc
            if "RateLimitError" in types or "ProviderCooldown" in types:
                raise HTTPException(
                    429,
                    "Chatbot is still busy. Would you like to check your cart or try a shorter request in a moment?",
                ) from exc
            if "TimeoutError" in types or "APITimeoutError" in types:
                raise HTTPException(
                    504,
                    "This request took too long. Would you like to check your cart or narrow down your request?",
                ) from exc
            raise HTTPException(
                502,
                "Chatbot lost its connection before finishing. Would you like to check your cart or your latest order?",
            ) from exc
        finally:
            await collection.update_one(
                {**owner, "lease": lock}, {"$unset": {"lease": "", "lease_until": ""}}
            )

    if not payload.stream:

        async def ignore(event, data):
            pass

        return await execute(ignore)

    async def stream():
        queue = asyncio.Queue()

        async def emit(event, data):
            await queue.put((event, data))

        async def produce():
            try:
                await emit("result", await execute(emit))
            except HTTPException as exc:
                await emit("error", {"message": exc.detail, "status": exc.status_code})
            except Exception:
                await emit(
                    "error",
                    {
                        "message": "The chat was interrupted. Would you like to check your cart or your latest order?"
                    },
                )

        task = asyncio.create_task(produce())
        try:
            yield f"event: session\ndata: {json.dumps({'session_id': session_id})}\n\n"
            while True:
                try:
                    event, data = await asyncio.wait_for(queue.get(), timeout=8)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield f"event: {event}\ndata: {json.dumps(jsonable_encoder(data))}\n\n"
                if event in {"result", "error"}:
                    break
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
