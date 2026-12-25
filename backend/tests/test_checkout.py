from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services.commerce import CommerceService


class Session:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False

    async def with_transaction(self, execute):
        return await execute(self)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("expired", "price_changed", "code"),
    [
        (True, False, "CONFIRMATION_EXPIRED"),
        (False, True, "CART_CHANGED"),
    ],
)
async def test_checkout_rejects_stale_quote_before_claim(
    monkeypatch, expired, price_changed, code
):
    snapshot = {
        "items": [{"dish_id": "D0001", "quantity": 1, "unit_price": 200}],
        "subtotal": 200,
        "delivery_fee": 49,
        "taxes": 10,
        "total": 259,
        "address": "Test address",
        "eta_minutes": 25,
    }
    confirmation = {
        "user_id": "owner",
        "cart_version": 1,
        "cart_snapshot": snapshot,
        "used": False,
        "expires_at": datetime.now(timezone.utc)
        + timedelta(seconds=-5 if expired else 60),
    }
    confirmations = SimpleNamespace(
        find_one=AsyncMock(return_value=confirmation), update_one=AsyncMock()
    )
    carts = SimpleNamespace(
        find_one=AsyncMock(return_value={"version": 1, "items": snapshot["items"]})
    )
    db = SimpleNamespace(
        confirmations=confirmations,
        carts=carts,
        client=SimpleNamespace(start_session=AsyncMock(return_value=Session())),
    )
    service = CommerceService(db)
    current = {**snapshot, "subtotal": 250} if price_changed else snapshot
    monkeypatch.setattr(service, "_validate_cart", AsyncMock(return_value=current))
    with pytest.raises(ValueError, match=code):
        await service.place_order("owner", "preview-id")
    confirmations.update_one.assert_not_awaited()
