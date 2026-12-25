import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent.loop import run_agent
from app.api.dependencies import get_current_user
from app.core.config import get_settings
from app.db.mongodb import get_db

router = APIRouter(tags=["agent"])
logger = logging.getLogger(__name__)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=64)
    stream: bool = False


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
        raise HTTPException(503, "Genie is unavailable")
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
            {**owner, "$or": [{"lease": {"$exists": False}}, {"lease_until": {"$lte": datetime.now(timezone.utc)}}]},
            {"$set": {"lease": lock, "lease_until": datetime.now(timezone.utc) + timedelta(
                seconds=get_settings().agent_timeout_seconds + 30
            )}, "$unset": {"pending": ""}},
        )
        if state is None:
            raise HTTPException(409, "Conversation already processing a message")

        async def save_progress(turns, restrictions):
            await collection.update_one(
                {**owner, "lease": lock},
                {"$set": {"turns": turns, "restrictions": restrictions, "updated_at": datetime.now(timezone.utc)}},
            )

        try:
            output, turns, pending, restrictions = await run_agent(
                payload.message.strip(), authorization, state, emit, save_progress,
            )
            await collection.update_one(
                {**owner, "lease": lock},
                {"$set": {"turns": turns, "pending": pending, "restrictions": restrictions, "updated_at": datetime.now(timezone.utc)}},
            )
            return {**output, "session_id": session_id}
        except Exception as exc:
            logger.warning("agent_failed request=%s session=%s error_type=%s",
                           request.state.request_id, session_id, type(exc).__name__)
            raise HTTPException(502, "Genie could not complete the request") from exc
        finally:
            await collection.update_one({**owner, "lease": lock}, {"$unset": {"lease": "", "lease_until": ""}})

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
                await emit("error", {"message": exc.detail})
            except Exception:
                await emit("error", {"message": "Genie could not complete the request"})

        task = asyncio.create_task(produce())
        try:
            yield f"event: session\ndata: {json.dumps({'session_id': session_id})}\n\n"
            while True:
                event, data = await queue.get()
                yield f"event: {event}\ndata: {json.dumps(jsonable_encoder(data))}\n\n"
                if event in {"result", "error"}:
                    break
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})
