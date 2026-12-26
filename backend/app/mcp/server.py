from mcp.server.fastmcp import Context, FastMCP
import logging

import jwt
from bson import ObjectId
from pydantic import BaseModel, StrictBool, StrictInt

from app.core.security import decode_access_token
from app.db.mongodb import get_db
from app.services.commerce import CommerceService


logger = logging.getLogger(__name__)


class ToolError(BaseModel):
    code: str
    message: str


class ToolSuccess(BaseModel):
    ok: bool = True
    data: dict | list[dict]


class ToolFailure(BaseModel):
    ok: bool = False
    error: ToolError


ToolResult = ToolSuccess | ToolFailure

mcp = FastMCP("Twiggy Commerce MCP", stateless_http=True, json_response=True)


def authenticated_user_id(ctx: Context) -> str:
    request = ctx.request_context.request
    authorization = request.headers.get("authorization", "")
    if not authorization.startswith("Bearer "):
        raise PermissionError("MISSING_BEARER_TOKEN")
    try:
        payload = decode_access_token(authorization[7:].strip())
    except jwt.PyJWTError as exc:
        raise PermissionError("INVALID_BEARER_TOKEN") from exc
    if not isinstance(payload.get("sub"), str) or not ObjectId.is_valid(payload["sub"]):
        raise PermissionError("INVALID_BEARER_TOKEN")
    return payload["sub"]


ERRORS = {
    "MISSING_BEARER_TOKEN": "A bearer token is required.",
    "INVALID_BEARER_TOKEN": "The bearer token is invalid or expired.",
    "QUANTITY_INVALID": "Quantity must be between 1 and 20.",
    "DISH_NOT_FOUND": "Dish not found.",
    "DISH_UNAVAILABLE": "This dish is unavailable.",
    "RESTAURANT_CLOSED": "The restaurant is closed.",
    "RESTAURANT_MISMATCH": "The cart contains items from another restaurant.",
    "CART_EMPTY": "The cart is empty.",
    "CART_CHANGED": "The cart or prices changed. Request a fresh preview.",
    "CART_NOT_FOUND": "No cart was found.",
    "ITEM_NOT_FOUND": "The cart item was not found.",
    "DIET_VIOLATION": "This dish conflicts with dietary restrictions.",
    "ALLERGEN_VIOLATION": "This dish conflicts with allergen restrictions.",
    "ETA_EXCEEDED": "The estimated delivery time exceeds the requested limit.",
    "BUDGET_EXCEEDED": "The total with fees exceeds the order budget.",
    "CONFIRMATION_INVALID": "The confirmation ID is invalid for this user.",
    "CONFIRMATION_ALREADY_USED": "The confirmation ID was already used.",
    "CONFIRMATION_EXPIRED": "The confirmation ID expired.",
    "HIGH_VALUE_APPROVAL_REQUIRED": "High-value orders require additional explicit approval.",
    "CANCELLATION_NOT_ALLOWED": "The order can no longer be cancelled.",
}


def error_result(code: str, message: str) -> ToolFailure:
    return ToolFailure(error=ToolError(code=code, message=message))


def tool_failure(exc: Exception, fallback: str) -> ToolFailure:
    code = str(exc)
    if isinstance(exc, (ValueError, LookupError, PermissionError)) and code in ERRORS:
        return error_result(code, ERRORS[code])
    logger.warning("mcp_tool_failed code=%s exception_type=%s", fallback, type(exc).__name__)
    return error_result(fallback, "Unable to complete this operation.")


@mcp.tool(name="search_restaurants", description="Search safe restaurants and matching dishes. Use query only for a named dish or restaurant. Use min_spice_level=4 for spicy dishes, and leave query unset for general preferences.")
async def search_restaurants(ctx: Context, query: str | None = None, city: str | None = None,
                             cuisine: str | None = None, diet: str | None = None,
                             excluded_allergens: list[str] | None = None, max_price: int | None = None,
                             budget: int | None = None, min_rating: float | None = None,
                             max_eta: int | None = None, spice_level: int | None = None,
                             open_status: bool | None = None, limit: int = 20, offset: int = 0,
                             min_spice_level: int | None = None) -> ToolResult:
    try:
        user_id = authenticated_user_id(ctx)
        return ToolSuccess(data=await CommerceService(get_db()).search_restaurants(
            user_id, city=city, cuisine=cuisine, query=query, diet=diet,
            excluded_allergens=excluded_allergens, max_price=max_price, budget=budget,
            min_rating=min_rating, max_eta=max_eta, spice_level=spice_level,
            open_status=open_status, limit=limit, offset=offset, min_spice_level=min_spice_level))
    except Exception as exc:
        return tool_failure(exc, "SEARCH_FAILED")


@mcp.tool(name="get_menu", description="Get a restaurant menu with hard restriction information.")
async def get_menu(ctx: Context, restaurant_id: str, query: str | None = None,
                   diet: str | None = None, excluded_allergens: list[str] | None = None,
                   max_price: int | None = None, spice_level: int | None = None,
                   budget: int | None = None, max_eta: int | None = None,
                   limit: int = 100, offset: int = 0) -> ToolResult:
    try:
        user_id = authenticated_user_id(ctx)
        return ToolSuccess(data=await CommerceService(get_db()).get_menu(
            restaurant_id, diet=diet, excluded_allergens=excluded_allergens, query=query,
            max_price=max_price, spice_level=spice_level, limit=limit, offset=offset, user_id=user_id,
            budget=budget, max_eta=max_eta))
    except LookupError:
        return error_result("RESTAURANT_NOT_FOUND", "Restaurant not found")
    except Exception as exc:
        return tool_failure(exc, "MENU_FAILED")


@mcp.tool(name="add_to_cart", description="Add a validated dish to the authenticated user's cart.")
async def add_to_cart(ctx: Context, dish_id: str, quantity: StrictInt = 1,
                      diet: str | None = None, excluded_allergens: list[str] | None = None,
                      budget: int | None = None, max_eta: int | None = None) -> ToolResult:
    try:
        user_id = authenticated_user_id(ctx)
        data = await CommerceService(get_db()).add_to_cart(user_id, dish_id, quantity, {"diet": diet, "allergens": excluded_allergens, "budget": budget, "max_eta": max_eta})
        return ToolSuccess(data=data)
    except Exception as exc:
        return tool_failure(exc, "COMMERCE_FAILED")


@mcp.tool(name="view_cart", description="View the authenticated user's current cart.")
async def view_cart(ctx: Context) -> ToolResult:
    try:
        user_id = authenticated_user_id(ctx)
        return ToolSuccess(data=await CommerceService(get_db()).view_cart(user_id))
    except Exception as exc:
        return tool_failure(exc, "CART_FAILED")


@mcp.tool(name="preview_order", description="Create a secure, expiring order confirmation snapshot.")
async def preview_order(ctx: Context, diet: str | None = None,
                        excluded_allergens: list[str] | None = None, budget: int | None = None, max_eta: int | None = None) -> ToolResult:
    try:
        user_id = authenticated_user_id(ctx)
        return ToolSuccess(data=await CommerceService(get_db()).preview_order(user_id, {"diet": diet, "allergens": excluded_allergens, "budget": budget, "max_eta": max_eta}))
    except Exception as exc:
        return tool_failure(exc, "COMMERCE_FAILED")


@mcp.tool(name="place_order", description="Place an order only with a valid, unused confirmation ID.")
async def place_order(ctx: Context, confirmation_id: str, high_value_approved: StrictBool = False) -> ToolResult:
    try:
        user_id = authenticated_user_id(ctx)
        data = await CommerceService(get_db()).place_order(user_id, confirmation_id, high_value_approved)
        return ToolSuccess(data=data)
    except Exception as exc:
        return tool_failure(exc, "COMMERCE_FAILED")


@mcp.tool(name="track_order", description="Track an order owned by the authenticated user.")
async def track_order(ctx: Context, order_id: str) -> ToolResult:
    try:
        user_id = authenticated_user_id(ctx)
        return ToolSuccess(data=await CommerceService(get_db()).track_order(user_id, order_id))
    except LookupError:
        return error_result("ORDER_NOT_FOUND", "Order not found")
    except Exception as exc:
        return tool_failure(exc, "TRACK_FAILED")


@mcp.tool(name="cancel_order", description="Cancel an eligible order owned by the authenticated user.")
async def cancel_order(ctx: Context, order_id: str, reason: str | None = None) -> ToolResult:
    try:
        user_id = authenticated_user_id(ctx)
        data = await CommerceService(get_db()).cancel_order(user_id, order_id, reason)
        return ToolSuccess(data=data)
    except Exception as exc:
        return tool_failure(exc, "COMMERCE_FAILED")


@mcp.tool(name="update_cart_item", description="Update a cart item quantity.")
async def update_cart_item(ctx: Context, item_id: str, quantity: StrictInt,
                           diet: str | None = None, excluded_allergens: list[str] | None = None,
                           budget: int | None = None, max_eta: int | None = None) -> ToolResult:
    try:
        user_id = authenticated_user_id(ctx)
        return ToolSuccess(data=await CommerceService(get_db()).update_cart_item(user_id, item_id, quantity, {"diet": diet, "allergens": excluded_allergens, "budget": budget, "max_eta": max_eta}))
    except Exception as exc:
        return tool_failure(exc, "CART_FAILED")


@mcp.tool(name="remove_from_cart", description="Remove an item from the cart.")
async def remove_from_cart(ctx: Context, item_id: str) -> ToolResult:
    try:
        user_id = authenticated_user_id(ctx)
        return ToolSuccess(data=await CommerceService(get_db()).remove_cart_item(user_id, item_id))
    except Exception as exc:
        return tool_failure(exc, "CART_FAILED")


@mcp.tool(name="clear_cart", description="Clear the authenticated user's cart.")
async def clear_cart(ctx: Context) -> ToolResult:
    try:
        user_id = authenticated_user_id(ctx)
        return ToolSuccess(data=await CommerceService(get_db()).clear_cart(user_id))
    except Exception as exc:
        return tool_failure(exc, "CLEAR_CART_FAILED")


@mcp.tool(name="get_order_history", description="List the authenticated user's order history.")
async def get_order_history(ctx: Context) -> ToolResult:
    try:
        user_id = authenticated_user_id(ctx)
        return ToolSuccess(data=await CommerceService(get_db()).list_orders(user_id))
    except Exception as exc:
        return tool_failure(exc, "HISTORY_FAILED")


@mcp.tool(name="get_user_preferences", description="Read the authenticated user's stored preferences.")
async def get_user_preferences(ctx: Context) -> ToolResult:
    try:
        user_id = authenticated_user_id(ctx)
        profile = await CommerceService(get_db()).get_profile(user_id)
        profile.pop("password_hash", None)
        return ToolSuccess(data=profile)
    except Exception as exc:
        return tool_failure(exc, "PREFERENCES_FAILED")
