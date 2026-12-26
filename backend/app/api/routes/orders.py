import asyncio
import json
import time

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, StrictBool

from app.core.security import decode_access_token
from app.api.dependencies import get_current_user
from app.api.errors import commerce_error
from app.db.mongodb import get_db
from app.services.commerce import CommerceService


router = APIRouter(tags=["orders"])


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    high_value_approved: StrictBool = False


class CancelRequest(BaseModel):
    reason: str | None = None


@router.post("/api/orders/preview")
async def preview_order(user_id: str = Depends(get_current_user)):
    try:
        return await CommerceService(get_db()).preview_order(user_id)
    except (LookupError, ValueError) as exc:
        return commerce_error(exc)


@router.post("/api/orders")
async def place_order(payload: PlaceOrderRequest, user_id: str = Depends(get_current_user)):
    try:
        return await CommerceService(get_db()).place_order(user_id, payload.confirmation_id, payload.high_value_approved)
    except (LookupError, ValueError, PermissionError) as exc:
        if isinstance(exc, PermissionError):
            raise HTTPException(403, "Operation is not permitted.") from exc
        return commerce_error(exc)


@router.get("/api/orders")
async def list_orders(user_id: str = Depends(get_current_user)):
    return await CommerceService(get_db()).list_orders(user_id)


@router.get("/api/orders/{order_id}")
async def track_order(order_id: str, user_id: str = Depends(get_current_user)):
    try:
        return await CommerceService(get_db()).track_order(user_id, order_id)
    except LookupError as exc:
        return commerce_error(exc)


@router.post("/api/orders/{order_id}/cancel")
async def cancel_order(order_id: str, payload: CancelRequest,
                       user_id: str = Depends(get_current_user)):
    try:
        return await CommerceService(get_db()).cancel_order(user_id, order_id, payload.reason)
    except (LookupError, ValueError) as exc:
        return commerce_error(exc)


@router.get("/api/orders/{order_id}/events")
async def order_events(order_id: str, user_id: str = Depends(get_current_user)):
    try:
        return await CommerceService(get_db()).track_order(user_id, order_id)
    except LookupError as exc:
        return commerce_error(exc)


@router.get("/api/orders/{order_id}/stream")
async def stream_order(order_id: str, user_id: str = Depends(get_current_user),
                       authorization: str = Header(default="")):
    service = CommerceService(get_db())
    try:
        initial = await service.track_order(user_id, order_id)
    except LookupError as exc:
        raise HTTPException(404, "Order not found") from exc

    expires_at = decode_access_token(authorization[7:].strip())["exp"]

    async def events():
        previous = None
        order = initial
        while time.time() < expires_at:
            if order["status"] != previous:
                yield f"event: order\ndata: {json.dumps(jsonable_encoder(order))}\n\n"
                previous = order["status"]
            else:
                yield ": keep-alive\n\n"
            if previous in {"DELIVERED", "CANCELLED"}:
                return
            await asyncio.sleep(3)
            order = await service.track_order(user_id, order_id)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
