from bson import ObjectId
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.dependencies import get_current_user
from app.db.mongodb import get_db
from app.services.guardrails import ALLOWED_CITIES, ALLOWED_DIETS, normalize_city, normalize_diet


router = APIRouter(tags=["profile"])


class ProfileUpdate(BaseModel):
    name: str | None = None
    address: str | None = None
    city: str | None = None
    diet: str | None = None
    allergens: list[str] | None = None
    budget: int | None = Field(default=None, strict=True, ge=0)
    lat: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    lng: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)


@router.get("/api/profile")
async def get_profile(user_id: str = Depends(get_current_user)):
    user = await get_db().users.find_one({"_id": ObjectId(user_id)})
    if not user:
        return {}
    user.pop("_id", None)
    user.pop("password_hash", None)
    return user


@router.patch("/api/profile")
async def update_profile(payload: ProfileUpdate, user_id: str = Depends(get_current_user)):
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    if "city" in updates:
        updates["city"] = normalize_city(updates["city"])
        if updates["city"] not in ALLOWED_CITIES:
            return {"detail": "Invalid city"}
    if "diet" in updates:
        updates["diet"] = normalize_diet(updates["diet"])
    if "diet" in updates and updates["diet"] not in ALLOWED_DIETS:
        return {"detail": "Invalid diet"}
    await get_db().users.update_one({"_id": ObjectId(user_id)}, {"$set": updates})
    return await get_profile(user_id)
