import json
from types import SimpleNamespace

import pytest

from fastapi import HTTPException

from app.api.routes import auth, cart, orders
from app.api.routes.cart import CartItemRequest


@pytest.mark.asyncio
async def test_cart_service_errors_are_http_conflicts(monkeypatch):
    class FailingCommerce:
        async def add_to_cart(self, *args):
            raise ValueError("RESTAURANT_CLOSED")

    monkeypatch.setattr(cart, "get_db", lambda: object())
    monkeypatch.setattr(cart, "CommerceService", lambda db: FailingCommerce())
    response = await cart.add_item(CartItemRequest(dish_id="D0001"), user_id="owner")
    assert response.status_code == 409
    assert json.loads(response.body) == {
        "code": "RESTAURANT_CLOSED",
        "message": "The restaurant is closed.",
    }


@pytest.mark.asyncio
async def test_missing_orders_are_http_not_found(monkeypatch):
    class FailingCommerce:
        async def track_order(self, *args):
            raise LookupError("ORDER_NOT_FOUND")

    monkeypatch.setattr(orders, "get_db", lambda: object())
    monkeypatch.setattr(orders, "CommerceService", lambda db: FailingCommerce())
    response = await orders.track_order("missing", user_id="owner")
    assert response.status_code == 404
    assert json.loads(response.body)["code"] == "ORDER_NOT_FOUND"


@pytest.mark.asyncio
async def test_evaluation_token_endpoint_is_disabled_in_production(monkeypatch):
    monkeypatch.setattr(
        auth, "get_settings", lambda: SimpleNamespace(production=True)
    )
    with pytest.raises(HTTPException) as error:
        await auth.eval_token(None, None)
    assert error.value.status_code == 404
