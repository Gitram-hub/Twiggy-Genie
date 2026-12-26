from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_current_user
from app.db.mongodb import get_db
from app.services.commerce import CommerceService


router = APIRouter(tags=["restaurants"])


@router.get("/api/restaurants")
async def search_restaurants(q: str | None = None, city: str | None = None,
                             cuisine: str | None = None, diet: str | None = None,
                             excluded_allergens: list[str] | None = Query(None),
                             max_price: int | None = None, budget: int | None = None,
                             min_rating: float | None = None, max_eta: int | None = None,
                             spice_level: int | None = None, open_status: bool | None = None,
                             min_spice_level: int | None = Query(None, ge=1, le=5),
                             limit: int = 20, offset: int = 0,
                             user_id: str = Depends(get_current_user)):
    return await CommerceService(get_db()).search_restaurants(
        user_id, city=city, cuisine=cuisine, query=q, diet=diet,
        excluded_allergens=excluded_allergens, max_price=max_price, budget=budget,
        min_rating=min_rating, max_eta=max_eta, spice_level=spice_level,
        open_status=open_status, limit=limit, offset=offset, min_spice_level=min_spice_level)


@router.get("/api/restaurants/{restaurant_id}")
async def get_restaurant(restaurant_id: str, user_id: str = Depends(get_current_user)):
    restaurant = await get_db().restaurants.find_one({"id": restaurant_id})
    if not restaurant:
        return {"code": "NOT_FOUND", "message": "Restaurant not found"}
    restaurant.pop("_id", None)
    return restaurant


@router.get("/api/restaurants/{restaurant_id}/menu")
async def get_menu(restaurant_id: str, q: str | None = None, diet: str | None = None,
                   excluded_allergens: list[str] | None = Query(None),
                   max_price: int | None = None, spice_level: int | None = None,
                   budget: int | None = Query(None, ge=0), max_eta: int | None = Query(None, ge=1),
                   limit: int = 100, offset: int = 0,
                   user_id: str = Depends(get_current_user)):
    try:
        return await CommerceService(get_db()).get_menu(
            restaurant_id, diet=diet, excluded_allergens=excluded_allergens,
            query=q, max_price=max_price, spice_level=spice_level,
            limit=limit, offset=offset, user_id=user_id, budget=budget, max_eta=max_eta)
    except LookupError as exc:
        return {"code": str(exc), "message": "Restaurant not found"}
