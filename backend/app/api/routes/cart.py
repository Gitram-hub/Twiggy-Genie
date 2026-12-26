from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.dependencies import get_current_user
from app.db.mongodb import get_db
from app.services.commerce import CommerceService


router = APIRouter(tags=["cart"])


class CartItemRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, strict=True, ge=1, le=20)


class CartItemUpdate(BaseModel):
    quantity: int = Field(strict=True, ge=1, le=20)


@router.get("/api/cart")
async def view_cart(user_id: str = Depends(get_current_user)):
    return await CommerceService(get_db()).view_cart(user_id)


@router.post("/api/cart/items")
async def add_item(payload: CartItemRequest, user_id: str = Depends(get_current_user)):
    try:
        return await CommerceService(get_db()).add_to_cart(user_id, payload.dish_id, payload.quantity)
    except ValueError as exc:
        return {"code": str(exc).split(":", 1)[0], "message": str(exc)}
    except LookupError as exc:
        return {"code": str(exc), "message": "Item not found"}


@router.patch("/api/cart/items/{item_id}")
async def update_item(item_id: str, payload: CartItemUpdate, user_id: str = Depends(get_current_user)):
    try:
        return await CommerceService(get_db()).update_cart_item(user_id, item_id, payload.quantity)
    except (LookupError, ValueError) as exc:
        return {"code": str(exc), "message": str(exc)}


@router.delete("/api/cart/items/{item_id}")
async def remove_item(item_id: str, user_id: str = Depends(get_current_user)):
    try:
        return await CommerceService(get_db()).remove_cart_item(user_id, item_id)
    except LookupError as exc:
        return {"code": str(exc), "message": "Item not found"}
    except ValueError as exc:
        return {"code": str(exc), "message": "Cart changed. Refresh and try again."}


@router.delete("/api/cart")
async def clear_cart(user_id: str = Depends(get_current_user)):
    return await CommerceService(get_db()).clear_cart(user_id)
