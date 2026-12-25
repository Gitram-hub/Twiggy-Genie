from fastapi import Header, HTTPException
from bson import ObjectId
import jwt

from app.core.security import decode_access_token


async def get_current_user(authorization: str = Header(default="", alias="Authorization")) -> str:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization[7:].strip()
    try:
        payload = decode_access_token(token)
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired bearer token")
    if not isinstance(payload.get("sub"), str) or not ObjectId.is_valid(payload["sub"]):
        raise HTTPException(status_code=401, detail="Invalid bearer token")
    return payload["sub"]
