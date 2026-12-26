from fastapi.responses import JSONResponse


MESSAGES = {
    "CART_EMPTY": "The cart is empty.",
    "CART_CHANGED": "The cart or its prices changed. Request a fresh preview.",
    "CART_NOT_FOUND": "No cart was found.",
    "DISH_NOT_FOUND": "Dish not found.",
    "DISH_UNAVAILABLE": "This dish is unavailable.",
    "ITEM_NOT_FOUND": "Cart item not found.",
    "ORDER_NOT_FOUND": "Order not found.",
    "RESTAURANT_NOT_FOUND": "Restaurant not found.",
    "RESTAURANT_CLOSED": "The restaurant is closed.",
    "RESTAURANT_MISMATCH": "The cart contains items from another restaurant.",
    "DIET_VIOLATION": "This dish conflicts with dietary restrictions.",
    "ALLERGEN_VIOLATION": "This dish conflicts with allergen restrictions.",
    "BUDGET_EXCEEDED": "The total with fees exceeds the order budget.",
    "ETA_EXCEEDED": "The estimated delivery time exceeds the requested limit.",
    "CONFIRMATION_INVALID": "The confirmation ID is invalid for this user.",
    "CONFIRMATION_ALREADY_USED": "The confirmation ID was already used.",
    "CONFIRMATION_EXPIRED": "The confirmation ID expired.",
    "HIGH_VALUE_APPROVAL_REQUIRED": "High-value orders require additional explicit approval.",
    "CANCELLATION_NOT_ALLOWED": "The order can no longer be cancelled.",
}


def commerce_error(exc: LookupError | ValueError) -> JSONResponse:
    code = str(exc).split(":", 1)[0]
    status_code = 404 if isinstance(exc, LookupError) else 409
    return JSONResponse(
        status_code=status_code,
        content={"code": code, "message": MESSAGES.get(code, "Commerce request could not be completed.")},
    )
