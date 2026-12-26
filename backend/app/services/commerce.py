import re
from collections import Counter
import secrets
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from pymongo import ReturnDocument

from app.core.config import get_settings
from app.services.guardrails import is_open_now, normalize_city, travel_minutes, validate_diet_allergens


def public_id(document: dict) -> dict:
    if not document:
        return document
    document = dict(document)
    document.pop("_id", None)
    return document


class CommerceService:
    def __init__(self, db):
        self.db = db

    async def get_profile(self, user_id: str) -> dict:
        doc = await self.db.users.find_one({"_id": ObjectId(user_id)})
        if not doc:
            return {}
        profile = public_id(doc)
        profile.pop("password_hash", None)
        favorites = Counter()
        cursor = self.db.orders.find({"user_id": user_id, "status": "DELIVERED"}, {"items": 1})
        async for order in cursor.sort("created_at", -1).limit(20):
            favorites.update({item["name"] for item in order["items"]})
        profile["frequent_dishes"] = [name for name, count in favorites.most_common(3) if count > 1]
        return profile

    async def search_restaurants(self, user_id: str, city: str | None = None, cuisine: str | None = None,
                                 query: str | None = None, diet: str | None = None,
                                 excluded_allergens: list[str] | None = None, max_price: int | None = None,
                                 budget: int | None = None, min_rating: float | None = None,
                                 max_eta: int | None = None, spice_level: int | None = None,
                                 open_status: bool | None = None, limit: int = 20, offset: int = 0,
                                 min_spice_level: int | None = None) -> dict:
        user = await self.db.users.find_one({"_id": ObjectId(user_id)})
        profile = user or {}
        city = city or profile.get("city")
        safe_profile = {
            **profile, "requested_diet": diet,
            "allergens": (profile.get("allergens") or []) + (excluded_allergens or []),
        }
        filters = {}
        if city:
            filters["city"] = normalize_city(city)
        if cuisine:
            filters["cuisine"] = {"$regex": re.escape(cuisine), "$options": "i"}
        if min_rating is not None:
            filters["rating"] = {"$gte": min_rating}
        if open_status is not False:
            filters["is_open"] = True
        limit = max(1, min(limit, 50))
        offset = max(0, offset)
        results = []
        matching_restaurants = 0
        effective_budget = min(
            (value for value in (budget, profile.get("budget")) if value is not None), default=None
        )
        open_found = False
        async for restaurant in self.db.restaurants.find(filters).sort([("rating", -1), ("id", 1)]):
            if is_open_now(restaurant) != (open_status is not False):
                continue
            open_found = True
            dish_filter = {"restaurant_id": restaurant["id"], "available": {"$ne": False}}
            if max_price is not None:
                dish_filter["price"] = {"$lte": max_price}
            if spice_level is not None:
                dish_filter["spice_level"] = spice_level
            elif min_spice_level is not None:
                dish_filter["spice_level"] = {"$gte": min_spice_level}
            if query and not any(query.casefold() in restaurant[key].casefold() for key in ("name", "cuisine")):
                dish_filter["name"] = {"$regex": re.escape(query), "$options": "i"}
            travel, fallback = travel_minutes(restaurant, profile)
            matching = []
            async for dish in self.db.dishes.find(dish_filter).sort([("rating", -1), ("price", 1)]):
                if not validate_diet_allergens(safe_profile, dish)[0]:
                    continue
                if effective_budget is not None and self._totals(dish["price"])[2] > effective_budget:
                    continue
                eta = dish["prep_minutes"] + travel
                if max_eta is not None and eta > max_eta:
                    continue
                matching.append({**public_id(dish), "eta_minutes": eta, "eta_uses_fallback": fallback})
                if len(matching) >= 5:
                    break
            if matching:
                matching_restaurants += 1
                if matching_restaurants <= offset:
                    continue
                results.append({**public_id(restaurant), "matching_dishes": matching})
                if len(results) >= limit:
                    break
        response = {"restaurants": results, "count": len(results), "offset": offset, "limit": limit}
        if not results and open_status is not False:
            response["empty_reason"] = "NO_MATCHING_DISHES" if open_found else "NO_OPEN_RESTAURANTS_FOR_FILTERS"
        response["effective_budget"] = effective_budget
        return response

    @staticmethod
    def _totals(subtotal):
        fee = 49 if 0 < subtotal < 499 else 0
        taxes = (subtotal + 19) // 20
        return fee, taxes, subtotal + fee + taxes

    async def get_menu(self, restaurant_id: str, diet: str | None = None,
                       excluded_allergens: list[str] | None = None, query: str | None = None,
                       max_price: int | None = None, spice_level: int | None = None,
                       limit: int = 100, offset: int = 0, user_id: str | None = None,
                       budget: int | None = None, max_eta: int | None = None) -> dict:
        restaurant = await self.db.restaurants.find_one({"id": restaurant_id})
        if not restaurant:
            raise LookupError("RESTAURANT_NOT_FOUND")
        profile = {}
        if user_id:
            profile = await self.db.users.find_one({"_id": ObjectId(user_id)}) or {}
        allergens = set(profile.get("allergens", []) + (excluded_allergens or []))
        limit = max(1, min(limit, 100))
        offset = max(0, offset)
        dish_filter: dict = {"restaurant_id": restaurant_id}
        if query:
            dish_filter["name"] = {"$regex": re.escape(query), "$options": "i"}
        if max_price is not None:
            dish_filter["price"] = {"$lte": max_price}
        if spice_level is not None:
            dish_filter["spice_level"] = spice_level
        cursor = self.db.dishes.find(dish_filter).sort([("rating", -1), ("price", 1), ("id", 1)])
        effective_budget = min(
            (value for value in (budget, profile.get("budget")) if value is not None), default=None
        )
        travel, fallback = travel_minutes(restaurant, profile)
        items = []
        matching = 0
        async for dish in cursor:
            eta = dish["prep_minutes"] + travel
            if max_eta is not None and eta > max_eta:
                continue
            if effective_budget is not None and self._totals(dish["price"])[2] > effective_budget:
                continue
            matching += 1
            if matching <= offset:
                continue
            safe_profile = {**profile, "requested_diet": diet, "allergens": list(allergens)}
            safe, violations = validate_diet_allergens(safe_profile, dish)
            item = public_id(dish)
            item["safe"] = safe
            item["restriction_violations"] = violations
            item["availability"] = (
                "closed" if not is_open_now(restaurant) else
                "unavailable" if dish.get("available") is False else "available"
            )
            item["eta_minutes"] = eta
            item["eta_uses_fallback"] = fallback
            items.append(item)
            if len(items) >= limit:
                break
        return {"restaurant": public_id(restaurant), "dishes": items, "count": len(items),
                "offset": offset, "limit": limit, "effective_budget": effective_budget}

    async def view_cart(self, user_id: str) -> dict:
        cart = await self._get_cart(user_id)
        return await self._cart_snapshot(user_id, cart)

    async def _get_cart(self, user_id):
        return await self.db.carts.find_one_and_update(
            {"user_id": user_id},
            {"$setOnInsert": {"items": [], "restaurant_id": None, "version": 1}},
            upsert=True, return_document=ReturnDocument.AFTER,
        )

    async def _save_cart(self, cart):
        version = cart["version"]
        cart["version"] = version + 1
        changed = await self.db.carts.replace_one({"user_id": cart["user_id"], "version": version}, cart)
        if changed.modified_count != 1:
            raise ValueError("CART_CHANGED")

    async def _validate_cart(self, user_id, cart, session=None, restrictions=None):
        return await self._cart_snapshot(user_id, cart, validate=True, session=session, restrictions=restrictions)

    async def _cart_snapshot(self, user_id: str, cart: dict, validate=False, session=None, restrictions=None) -> dict:
        profile = await self.db.users.find_one({"_id": ObjectId(user_id)}, session=session) or {}
        if restrictions:
            profile["allergens"] = (profile.get("allergens") or []) + (restrictions.get("allergens") or [])
            profile["requested_diet"] = restrictions.get("diet")
            profile["budget"] = min(
                (value for value in (profile.get("budget"), restrictions.get("budget")) if value is not None),
                default=None,
            )
        items = []
        subtotal = 0
        restaurant = None
        eta = 0
        fallback = False
        for cart_item in cart.get("items", []):
            dish = await self.db.dishes.find_one({"id": cart_item["dish_id"]}, session=session)
            if not dish or (validate and dish.get("available") is False):
                if validate:
                    raise ValueError("DISH_UNAVAILABLE")
                continue
            if validate:
                safe, violations = validate_diet_allergens(profile, dish)
                if not safe:
                    raise ValueError("ALLERGEN_VIOLATION" if "allergen" in violations else "DIET_VIOLATION")
            line_total = dish["price"] * cart_item["quantity"]
            subtotal += line_total
            items.append({"item_id": cart_item["item_id"], "dish_id": dish["id"], "name": dish["name"],
                          "quantity": cart_item["quantity"], "unit_price": dish["price"],
                          "line_total": line_total, "veg_type": dish["veg_type"],
                          "jain_friendly": dish.get("jain_friendly", False),
                          "allergens": dish.get("allergens")})
            if restaurant is None:
                restaurant = await self.db.restaurants.find_one({"id": dish["restaurant_id"]}, session=session)
            if validate and (not restaurant or not is_open_now(restaurant)):
                raise ValueError("RESTAURANT_CLOSED")
            eta = max(eta, dish["prep_minutes"])
        if restaurant:
            travel, fallback = travel_minutes(restaurant, profile)
            eta += travel
        if validate and restrictions and restrictions.get("max_eta") is not None and eta > restrictions["max_eta"]:
            raise ValueError("ETA_EXCEEDED")
        delivery_fee, taxes, total = self._totals(subtotal)
        budget = (profile or {}).get("budget")
        warnings = []
        if budget is not None and total > budget:
            if validate:
                raise ValueError("BUDGET_EXCEEDED")
            warnings.append({"code": "BUDGET_EXCEEDED", "message": f"Cart total ₹{total} exceeds budget ₹{budget}"})
        return {"restaurant": public_id(restaurant) if restaurant else None, "items": items,
                "subtotal": subtotal, "delivery_fee": delivery_fee, "taxes": taxes,
                "total": total, "eta_minutes": eta, "eta_uses_fallback": fallback, "budget_warning": warnings,
                "cart_version": cart.get("version", 1), "address": (profile or {}).get("address")}

    async def add_to_cart(self, user_id: str, dish_id: str, quantity: int, restrictions=None) -> dict:
        if quantity < 1 or quantity > 20:
            raise ValueError("QUANTITY_INVALID")
        dish = await self.db.dishes.find_one({"id": dish_id})
        if not dish:
            raise LookupError("DISH_NOT_FOUND")
        restaurant = await self.db.restaurants.find_one({"id": dish["restaurant_id"]})
        if dish.get("available") is False:
            raise ValueError("DISH_UNAVAILABLE")
        if not restaurant or not is_open_now(restaurant):
            raise ValueError("RESTAURANT_CLOSED")
        cart = await self._get_cart(user_id)
        if cart.get("restaurant_id") and cart["restaurant_id"] != restaurant["id"]:
            raise ValueError("RESTAURANT_MISMATCH")
        existing = next((i for i in cart["items"] if i["dish_id"] == dish_id), None)
        if existing:
            if existing["quantity"] + quantity > 20:
                raise ValueError("QUANTITY_INVALID")
            existing["quantity"] += quantity
        else:
            cart["items"].append({"item_id": secrets.token_urlsafe(10), "dish_id": dish_id,
                                  "quantity": quantity})
        cart["restaurant_id"] = restaurant["id"]
        await self._validate_cart(user_id, cart, restrictions=restrictions)
        await self._save_cart(cart)
        return await self.view_cart(user_id)

    async def update_cart_item(self, user_id: str, item_id: str, quantity: int, restrictions=None) -> dict:
        if quantity < 1 or quantity > 20:
            raise ValueError("QUANTITY_INVALID")
        cart = await self.db.carts.find_one({"user_id": user_id})
        if not cart:
            raise LookupError("CART_NOT_FOUND")
        for item in cart["items"]:
            if item["item_id"] == item_id:
                item["quantity"] = quantity
                break
        else:
            raise LookupError("ITEM_NOT_FOUND")
        await self._validate_cart(user_id, cart, restrictions=restrictions)
        await self._save_cart(cart)
        return await self.view_cart(user_id)

    async def remove_cart_item(self, user_id: str, item_id: str) -> dict:
        cart = await self.db.carts.find_one({"user_id": user_id})
        if not cart:
            raise LookupError("CART_NOT_FOUND")
        original = len(cart["items"])
        cart["items"] = [i for i in cart["items"] if i["item_id"] != item_id]
        if len(cart["items"]) == original:
            raise LookupError("ITEM_NOT_FOUND")
        if not cart["items"]:
            cart["restaurant_id"] = None
        await self._save_cart(cart)
        return await self.view_cart(user_id)

    async def clear_cart(self, user_id: str) -> dict:
        await self.db.carts.update_one(
            {"user_id": user_id}, {"$set": {"items": [], "restaurant_id": None}, "$inc": {"version": 1}},
            upsert=True,
        )
        return await self.view_cart(user_id)

    async def preview_order(self, user_id: str, restrictions=None) -> dict:
        cart = await self.db.carts.find_one({"user_id": user_id})
        if not cart or not cart.get("items"):
            raise ValueError("CART_EMPTY")
        snapshot = await self._validate_cart(user_id, cart, restrictions=restrictions)
        confirmation_id = secrets.token_urlsafe(32)
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=get_settings().confirmation_minutes)
        await self.db.confirmations.insert_one({
            "confirmation_id": confirmation_id,
            "user_id": user_id,
            "cart_version": cart["version"],
            "cart_snapshot": snapshot,
            "restrictions": restrictions,
            "expires_at": expires_at,
            "used": False,
            "created_at": datetime.now(timezone.utc),
        })
        return {"cart": snapshot, "final_payable": snapshot["total"],
                "delivery_address": snapshot["address"],
                "eta_minutes": snapshot["eta_minutes"], "warnings": snapshot["budget_warning"],
                "confirmation_required": True, "confirmation_id": confirmation_id,
                "confirmation_expires_at": expires_at.isoformat(),
                "requires_additional_confirmation": snapshot["total"] > 2000}

    async def place_order(self, user_id: str, confirmation_id: str, high_value_approved: bool = False) -> dict:
        async def commit(session):
            now = datetime.now(timezone.utc)
            confirmation = await self.db.confirmations.find_one(
                {"confirmation_id": confirmation_id, "user_id": user_id}, session=session,
            )
            if not confirmation:
                raise LookupError("CONFIRMATION_INVALID")
            if confirmation.get("used"):
                raise ValueError("CONFIRMATION_ALREADY_USED")
            expires_at = confirmation["expires_at"]
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at <= now:
                raise ValueError("CONFIRMATION_EXPIRED")
            cart = await self.db.carts.find_one({"user_id": user_id}, session=session)
            if not cart or cart["version"] != confirmation["cart_version"]:
                raise ValueError("CART_CHANGED")
            if not cart.get("items"):
                raise ValueError("CART_EMPTY")
            snapshot = await self._validate_cart(
                user_id, cart, session=session, restrictions=confirmation.get("restrictions"),
            )
            previous = confirmation["cart_snapshot"]
            for key in ("items", "subtotal", "delivery_fee", "taxes", "total", "address", "eta_minutes"):
                if previous.get(key) != snapshot[key]:
                    raise ValueError("CART_CHANGED")
            if snapshot["total"] > 2000 and not high_value_approved:
                raise ValueError("HIGH_VALUE_APPROVAL_REQUIRED")
            order_id = "O-" + secrets.token_hex(8).upper()
            order = {
                "order_id": order_id, "user_id": user_id, "restaurant_id": cart["restaurant_id"],
                **{key: snapshot[key] for key in ("items", "subtotal", "delivery_fee", "taxes", "total",
                                                  "eta_minutes", "eta_uses_fallback")},
                "status": "PLACED", "cancellable": True, "created_at": now,
                "next_transition_at": now + timedelta(seconds=get_settings().order_transition_seconds),
            }
            claimed = await self.db.confirmations.update_one(
                {"_id": confirmation["_id"], "used": False, "expires_at": {"$gt": now}},
                {"$set": {"used": True, "used_at": now}}, session=session,
            )
            if claimed.modified_count != 1:
                raise ValueError("CONFIRMATION_ALREADY_USED")
            changed = await self.db.carts.update_one(
                {"user_id": user_id, "version": cart["version"]},
                {"$set": {"items": [], "restaurant_id": None}, "$inc": {"version": 1}},
                session=session,
            )
            if changed.modified_count != 1:
                raise ValueError("CART_CHANGED")
            await self.db.orders.insert_one(order, session=session)
            await self.db.order_events.insert_one(
                {"order_id": order_id, "status": "PLACED", "at": now}, session=session,
            )
            return public_id(order)

        async with await self.db.client.start_session() as session:
            return await session.with_transaction(commit)

    async def track_order(self, user_id: str, order_id: str) -> dict:
        order = await self.db.orders.find_one({"order_id": order_id, "user_id": user_id})
        if not order or order["user_id"] != user_id:
            raise LookupError("ORDER_NOT_FOUND")
        events = await self.db.order_events.find({"order_id": order_id}).sort("at", 1).to_list(20)
        result = public_id(order)
        result["status_history"] = [{"status": e["status"], "at": e["at"].isoformat()} for e in events]
        result["cancellation_available"] = order.get("cancellable", False)
        return result

    async def cancel_order(self, user_id: str, order_id: str, reason: str | None = None) -> dict:
        order = await self.db.orders.find_one({"order_id": order_id, "user_id": user_id})
        if not order or order["user_id"] != user_id:
            raise LookupError("ORDER_NOT_FOUND")
        if order["status"] not in {"PLACED", "ACCEPTED", "PREPARING"}:
            raise ValueError("CANCELLATION_NOT_ALLOWED")
        now = datetime.now(timezone.utc)
        async def cancel(session):
            updated = await self.db.orders.update_one(
                {"order_id": order_id, "user_id": user_id, "status": {"$in": ["PLACED", "ACCEPTED", "PREPARING"]}},
                {"$set": {"status": "CANCELLED", "cancellable": False, "cancelled_at": now,
                          "cancel_reason": reason}, "$unset": {"next_transition_at": ""}},
                session=session,
            )
            if not updated.modified_count:
                raise ValueError("CANCELLATION_NOT_ALLOWED")
            await self.db.order_events.insert_one(
                {"order_id": order_id, "status": "CANCELLED", "at": now}, session=session,
            )

        async with await self.db.client.start_session() as session:
            await session.with_transaction(cancel)
        return {"order_id": order_id, "status": "CANCELLED", "reason": reason}

    async def list_orders(self, user_id: str) -> list[dict]:
        orders = await self.db.orders.find({"user_id": user_id}).sort("created_at", -1).to_list(100)
        return [public_id(order) for order in orders]
