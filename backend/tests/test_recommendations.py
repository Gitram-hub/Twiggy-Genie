from app.agent.recommendations import catalogue_candidates


def test_menu_recommendation_uses_fees_and_leaves_missing_allergens_unknown():
    dish = {
        "id": "D1", "name": "Soup", "price": 200, "rating": 4.1, "veg_type": "veg",
        "eta_minutes": 31, "eta_uses_fallback": True, "spice_level": 4,
        "safe": True, "availability": "available",
    }
    result = {
        "restaurant": {"name": "Kitchen"}, "effective_budget": 250,
        "dishes": [dish, {**dish, "id": "D2", "availability": "closed"},
                   {**dish, "id": "D3", "safe": False}],
    }
    candidates = dict(catalogue_candidates(
        "get_menu", result, {"diet": "veg", "max_eta": 30, "spice_level": 4},
        {"allergens": ["peanut"]},
    ))
    assert set(candidates) == {"D1"}
    why = candidates["D1"]["why"]
    assert why["budget"]["matches"] is False
    assert why["allergens"] == {"listed": None, "excluded": ["peanut"], "matches": None}
    assert why["spice"]["matches"] is True
    assert why["delivery"] == {"limit": 30, "uses_fallback": True, "matches": False}
