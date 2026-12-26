import asyncio
import secrets
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, verify_password
from app.db.mongodb import get_db
from app.services.guardrails import ALLOWED_CITIES, ALLOWED_DIETS, normalize_city, normalize_diet


router = APIRouter(tags=["auth"])


async def throttle(request: Request, action: str, maximum: int):
    now = datetime.now(timezone.utc)
    client = request.client.host if request.client else "unknown"
    window = int(now.timestamp() // 60)
    hits = await get_db().eval_token_limits.find_one_and_update(
        {"_id": f"{action}:{client}:{window}"},
        {"$inc": {"count": 1}, "$setOnInsert": {"expires_at": now + timedelta(minutes=2)}},
        upsert=True, return_document=ReturnDocument.AFTER,
    )
    if hits["count"] > maximum:
        raise HTTPException(429, "Too many requests", headers={"Retry-After": "60"})


async def create_user_with_cart(db, document: dict) -> str:
    async def create(session):
        result = await db.users.insert_one(document, session=session)
        user_id = str(result.inserted_id)
        await db.carts.insert_one(
            {"user_id": user_id, "items": [], "restaurant_id": None, "version": 1},
            session=session,
        )
        return user_id

    async with await db.client.start_session() as session:
        return await session.with_transaction(create)


class SignupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    address: str | None = Field(default=None, max_length=500)
    city: str = "Bengaluru"
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list, max_length=30)
    budget: int | None = Field(default=None, ge=0, strict=True)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class EvalTokenRequest(BaseModel):
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list, max_length=30)
    city: str = "Bengaluru"
    budget: int | None = Field(default=None, ge=0, strict=True)


@router.post("/api/auth/signup")
async def signup(payload: SignupRequest, request: Request):
    await throttle(request, "signup", 15)
    diet = normalize_diet(payload.diet)
    if diet not in ALLOWED_DIETS:
        raise HTTPException(status_code=422, detail="Invalid diet")
    city = normalize_city(payload.city)
    if city not in ALLOWED_CITIES:
        raise HTTPException(status_code=422, detail="Invalid city")
    db = get_db()
    if await db.users.find_one({"email": str(payload.email).lower()}):
        raise HTTPException(status_code=409, detail="Email already registered")
    document = payload.model_dump()
    document["email"] = str(payload.email).lower()
    document["city"] = city
    document["diet"] = diet
    document["password_hash"] = await asyncio.to_thread(hash_password, document.pop("password"))
    try:
        user_id = await create_user_with_cart(db, document)
    except DuplicateKeyError as exc:
        raise HTTPException(409, "Email already registered") from exc
    return {"access_token": create_access_token(user_id), "token_type": "bearer", "user_id": user_id}


@router.post("/api/auth/login")
async def login(payload: LoginRequest, request: Request):
    await throttle(request, "login", 30)
    db = get_db()
    user = await db.users.find_one({"email": str(payload.email).lower()})
    if not user or not await asyncio.to_thread(verify_password, payload.password, user.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return {"access_token": create_access_token(str(user["_id"])), "token_type": "bearer",
            "user_id": str(user["_id"])}


@router.post("/api/eval/token")
async def eval_token(payload: EvalTokenRequest, request: Request):
    if get_settings().production:
        raise HTTPException(404, "Not found")
    city = normalize_city(payload.city)
    diet = normalize_diet(payload.diet)
    if diet not in ALLOWED_DIETS:
        raise HTTPException(status_code=422, detail="Invalid diet")
    if city not in ALLOWED_CITIES:
        raise HTTPException(status_code=422, detail="Invalid city")
    db = get_db()
    await throttle(request, "evaluation", 60)
    token_profile = {
        "name": "Evaluation User",
        "email": f"eval-{secrets.token_hex(12)}@twiggy.local",
        "diet": diet,
        "allergens": [str(a).lower().replace(" ", "_") for a in payload.allergens],
        "city": city,
        "budget": payload.budget,
        "address": f"Central {city}",
        "eval_profile": True,
    }
    user_id = await create_user_with_cart(db, token_profile)
    return {"token": create_access_token(user_id)}
