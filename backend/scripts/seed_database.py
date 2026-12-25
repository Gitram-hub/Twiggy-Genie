import asyncio
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "twiggy_genie_v1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.mongodb import connect_db, close_db, get_db  # noqa: E402
from app.db.indexes import create_indexes  # noqa: E402
from pymongo import ReplaceOne  # noqa: E402
from pymongo.errors import OperationFailure, PyMongoError, ServerSelectionTimeoutError  # noqa: E402


def load_dataset():
    restaurants = json.loads((DATASET / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((DATASET / "dishes.json").read_text(encoding="utf-8"))
    restaurant_ids = {row["id"] for row in restaurants}
    if len(restaurant_ids) != len(restaurants) or len({row["id"] for row in dishes}) != len(dishes):
        raise ValueError("Dataset contains duplicate identifiers.")
    cities = {"Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"}
    for row in restaurants:
        if not (
            row["id"].startswith("R") and row["city"] in cities and isinstance(row["cuisine"], str)
            and type(row["is_open"]) is bool and -90 <= row["lat"] <= 90 and -180 <= row["lng"] <= 180
            and 0 <= row["rating"] <= 5
        ):
            raise ValueError(f"Invalid restaurant record {row['id']}")
    for row in dishes:
        if not (
            row["id"].startswith("D") and row["restaurant_id"] in restaurant_ids
            and row["veg_type"] in {"veg", "egg", "nonveg"} and type(row["jain_friendly"]) is bool
            and isinstance(row["allergens"], list) and all(isinstance(a, str) for a in row["allergens"])
            and 0 <= row["spice_level"] <= 5 and row["price"] > 0 and row["prep_minutes"] > 0
            and 0 <= row["rating"] <= 5 and type(row.get("available", True)) is bool
        ):
            raise ValueError(f"Invalid dish record {row['id']}")
    return restaurants, dishes


async def seed() -> bool:
    try:
        restaurants, dishes = load_dataset()
        await connect_db()
        db = get_db()
        await create_indexes(db)
        for collection, records in ((db.restaurants, restaurants), (db.dishes, dishes)):
            await collection.bulk_write(
                [ReplaceOne({"id": row["id"]}, row, upsert=True) for row in records], ordered=False,
            )
        print(json.dumps({
            "restaurants": await db.restaurants.count_documents({}),
            "dishes": await db.dishes.count_documents({}),
            "cities": await db.restaurants.distinct("city"),
        }))
        return True
    except OperationFailure as exc:
        if exc.code == 8000:
            print(
                "MongoDB authentication failed. Set MONGODB_URI in backend/.env "
                "to a valid MongoDB URI with the correct username and password.",
                file=sys.stderr,
            )
        else:
            print(f"MongoDB operation failed (code {exc.code}).", file=sys.stderr)
        return False
    except ServerSelectionTimeoutError:
        print(
            "Could not reach MongoDB. Check that the server is running and that "
            "MONGODB_URI in backend/.env is reachable.",
            file=sys.stderr,
        )
        return False
    except (KeyError, TypeError, ValueError) as exc:
        print(f"Invalid dataset: {exc}", file=sys.stderr)
        return False
    except FileNotFoundError as exc:
        print(f"Seed data file is missing: {exc.filename}", file=sys.stderr)
        return False
    except PyMongoError as exc:
        print(f"MongoDB error: {type(exc).__name__}", file=sys.stderr)
        return False
    finally:
        await close_db()


if __name__ == "__main__":
    raise SystemExit(0 if asyncio.run(seed()) else 1)
