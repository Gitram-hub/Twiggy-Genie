from motor.motor_asyncio import AsyncIOMotorClient
from app.core.config import get_settings


client: AsyncIOMotorClient | None = None


async def connect_db() -> None:
    global client
    settings = get_settings()
    client = AsyncIOMotorClient(settings.mongodb_uri, serverSelectionTimeoutMS=8000, tz_aware=True)
    await client.admin.command("ping")


async def close_db() -> None:
    global client
    if client:
        client.close()
        client = None


def get_db():
    if client is None:
        raise RuntimeError("MongoDB has not been initialized")
    return client[get_settings().mongodb_db]
