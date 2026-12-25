import asyncio
import logging
from datetime import datetime, timedelta, timezone

from pymongo.errors import PyMongoError

from app.core.config import get_settings
from app.db.mongodb import connect_db, close_db, get_db


TRANSITIONS = {
    "PLACED": "ACCEPTED",
    "ACCEPTED": "PREPARING",
    "PREPARING": "OUT_FOR_DELIVERY",
    "OUT_FOR_DELIVERY": "DELIVERED",
}
logger = logging.getLogger(__name__)


async def run_once():
    db = get_db()
    now = datetime.now(timezone.utc)
    cursor = db.orders.find({
        "status": {"$in": list(TRANSITIONS)},
        "next_transition_at": {"$lte": now},
    }).limit(100)
    async for order in cursor:
        next_status = TRANSITIONS[order["status"]]
        async def transition(session):
            updated = await db.orders.update_one(
                {"_id": order["_id"], "status": order["status"], "next_transition_at": {"$lte": now}},
                {"$set": {
                    "status": next_status,
                    "next_transition_at": now + timedelta(seconds=get_settings().order_transition_seconds),
                    "cancellable": next_status in {"PLACED", "ACCEPTED", "PREPARING"},
                }},
                session=session,
            )
            if updated.modified_count:
                await db.order_events.insert_one(
                    {"order_id": order["order_id"], "status": next_status, "at": now},
                    session=session,
                )

        async with await db.client.start_session() as session:
            await session.with_transaction(transition)


async def main():
    await connect_db()
    try:
        while True:
            try:
                await run_once()
            except PyMongoError as exc:
                logger.warning("order_simulator_retry error_type=%s", type(exc).__name__)
                await asyncio.sleep(5)
            else:
                await asyncio.sleep(1)
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(main())
