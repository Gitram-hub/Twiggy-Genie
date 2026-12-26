import re

from app.services.commerce import CommerceService
from app.services.guardrails import normalize_diet, validate_diet_allergens


MARKER = re.compile(r"\[\[dish:([\w-]+)\]\]")


def catalogue_candidates(tool, data, arguments, profile):
    if tool == "search_restaurants" and arguments.get("open_status") is not False:
        menus = [
            (restaurant, restaurant["matching_dishes"])
            for restaurant in data["restaurants"]
        ]
    elif tool == "get_menu" and data.get("restaurant"):
        menus = [(data["restaurant"], [
            dish for dish in data["dishes"]
            if dish["safe"] and dish["availability"] == "available"
        ])]
    else:
        return

    for restaurant, dishes in menus:
        for dish in dishes:
            yield dish["id"], recommendation_card(dish, restaurant, data, arguments, profile)


def recommendation_card(dish, restaurant, data, arguments, profile):
    price = dish.get("price")
    fee, tax, total = CommerceService._totals(price) if price is not None else (None, None, None)
    budget = data.get("effective_budget")
    eta = dish.get("eta_minutes")
    max_eta = arguments.get("max_eta")
    spice = dish.get("spice_level")
    exact_spice = arguments.get("spice_level")
    min_spice = arguments.get("min_spice_level")
    diets = list(dict.fromkeys(
        normalize_diet(value)
        for value in (profile.get("diet"), arguments.get("diet")) if value
    ))
    diets = [diet for diet in diets if diet in {"veg", "jain", "eggetarian", "nonveg"}]
    veg_type = dish.get("veg_type")
    exclusions = list(dict.fromkeys(
        (profile.get("allergens") or []) + (arguments.get("excluded_allergens") or [])
    ))
    allergens = dish.get("allergens")
    known_allergens = isinstance(allergens, list) and all(isinstance(a, str) for a in allergens)
    violations = validate_diet_allergens(
        {"diet": profile.get("diet"), "requested_diet": arguments.get("diet"), "allergens": exclusions},
        dish,
    )[1]
    return {
        "id": dish["id"],
        "name": dish["name"],
        "restaurant": restaurant["name"],
        "price": price,
        "rating": dish.get("rating"),
        "eta_minutes": eta,
        "why": {
            "budget": {
                "limit": budget, "total": total, "delivery": fee, "tax": tax,
                "matches": total <= budget if total is not None and budget is not None else None,
            },
            "diet": {
                "type": veg_type, "filters": diets, "jain_friendly": dish.get("jain_friendly") is True,
                "matches": (
                    "diet" not in violations and ("nonveg" not in diets or veg_type == "nonveg")
                    if diets else None
                ),
            },
            "allergens": {
                "listed": allergens if known_allergens else None,
                "excluded": exclusions,
                "matches": "allergen" not in violations if known_allergens and exclusions else None,
            },
            "spice": {
                "level": spice, "exact": exact_spice, "minimum": min_spice,
                "matches": (
                    spice == exact_spice if exact_spice is not None else
                    spice >= min_spice if spice is not None and min_spice is not None else None
                ),
            },
            "delivery": {
                "limit": max_eta, "uses_fallback": dish.get("eta_uses_fallback") is True,
                "matches": eta <= max_eta if eta is not None and max_eta is not None else None,
            },
        },
    }


def extract_recommendations(reply, candidates):
    ids = dict.fromkeys(MARKER.findall(reply))
    return MARKER.sub("", reply).strip(), [
        candidates[dish_id] for dish_id in ids if dish_id in candidates
    ]
