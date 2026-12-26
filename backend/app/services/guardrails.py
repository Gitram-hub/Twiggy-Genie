import math
from datetime import datetime, time
from zoneinfo import ZoneInfo

from app.core.config import get_settings


ALLOWED_DIETS = {"veg", "jain", "eggetarian", "nonveg"}
ALLOWED_CITIES = {"Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"}


def normalize_city(value: str) -> str:
    aliases = {"bangalore": "Bengaluru", "bengaluru": "Bengaluru", "bombay": "Mumbai",
               "mumbai": "Mumbai", "new delhi": "Delhi", "delhi": "Delhi",
               "hyderabad": "Hyderabad", "chennai": "Chennai", "madras": "Chennai", "pune": "Pune"}
    return aliases.get(value.strip().lower(), value.strip())


def haversine_minutes(lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlng / 2) ** 2
    distance_km = 2 * radius * math.asin(min(1, math.sqrt(a)))
    travel = round(distance_km / get_settings().delivery_speed_kmph * 60)
    return max(5, travel)


def is_open_now(restaurant: dict, now: datetime | None = None) -> bool:
    if not restaurant.get("is_open"):
        return False
    now = now or datetime.now(ZoneInfo("Asia/Kolkata"))
    opening = restaurant.get("open_hours") or "10:00-23:00"
    if not isinstance(opening, str):
        return False
    try:
        start_text, end_text = opening.split("-")
        start = time.fromisoformat(start_text)
        end = time.fromisoformat(end_text)
        current = now.time().replace(tzinfo=None)
        if start <= end:
            return start <= current <= end
        return current >= start or current <= end
    except (ValueError, AttributeError):
        return False


def normalize_diet(value: str) -> str:
    value = value.strip().casefold().replace("-", "").replace(" ", "")
    return {
        "vegetarian": "veg",
        "vegan": "veg",
        "plantbased": "veg",
        "nonvegetarian": "nonveg",
        "egg": "eggetarian",
    }.get(value, value)


def normalize_allergen(value: str) -> str:
    value = " ".join(value.casefold().replace("_", " ").replace("-", " ").split())
    aliases = {"peanuts": "peanut", "groundnut": "peanut", "groundnuts": "peanut",
               "treenut": "tree nut", "treenuts": "tree nut", "tree nuts": "tree nut",
               "milk": "dairy", "lactose": "dairy", "eggs": "egg",
               "soybean": "soy", "soybeans": "soy", "wheat": "gluten",
               "shrimp": "shellfish", "prawn": "shellfish", "prawns": "shellfish"}
    return aliases.get(value, value)


def validate_diet_allergens(profile: dict, dish: dict) -> tuple[bool, list[str]]:
    violations = []
    diets = {normalize_diet(value) for value in (profile.get("diet"), profile.get("requested_diet")) if value}
    veg_type = dish.get("veg_type")
    if (
        veg_type not in {"veg", "egg", "nonveg"}
        or (diets & {"veg", "jain"} and veg_type != "veg")
        or ("jain" in diets and not dish.get("jain_friendly"))
        or ("eggetarian" in diets and veg_type == "nonveg")
    ):
        violations.append("diet")

    excluded = {normalize_allergen(a) for a in profile.get("allergens") or []}
    metadata = dish.get("allergens")
    if excluded and (
        not isinstance(metadata, list) or any(not isinstance(a, str) for a in metadata)
        or ("egg" in excluded and veg_type == "egg")
        or excluded.intersection(normalize_allergen(a) for a in metadata)
    ):
        violations.append("allergen")
    return not violations, violations


def travel_minutes(restaurant: dict, profile: dict) -> tuple[int, bool]:
    coordinates = [restaurant.get("lat"), restaurant.get("lng"), profile.get("lat"), profile.get("lng")]
    if all(isinstance(value, (int, float)) for value in coordinates):
        return haversine_minutes(*coordinates), False
    return get_settings().fallback_travel_minutes, True
