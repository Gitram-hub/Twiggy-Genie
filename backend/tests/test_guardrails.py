from app.services.guardrails import ALLOWED_CITIES, ALLOWED_DIETS, normalize_city, validate_diet_allergens


def test_diet_and_allergen_guardrails():
    profile = {"diet": "veg", "allergens": ["peanut"]}
    dish = {"veg_type": "veg", "jain_friendly": True, "allergens": ["peanut"]}
    safe, violations = validate_diet_allergens(profile, dish)
    assert not safe
    assert "allergen" in violations


def test_nonveg_rejected_for_vegetarian():
    profile = {"diet": "veg", "allergens": []}
    dish = {"veg_type": "nonveg", "jain_friendly": False, "allergens": []}
    safe, violations = validate_diet_allergens(profile, dish)
    assert not safe
    assert "diet" in violations


def test_city_and_diet_normalization():
    assert normalize_city("Bangalore") == "Bengaluru"
    assert normalize_city("Bombay") == "Mumbai"
    assert ALLOWED_DIETS == {"veg", "jain", "eggetarian", "nonveg"}
    assert "Pune" in ALLOWED_CITIES


def test_eggs_aliases_and_unknown_allergen_metadata():
    dish = {"veg_type": "egg", "jain_friendly": False, "allergens": []}
    assert not validate_diet_allergens({"diet": "veg"}, dish)[0]
    assert validate_diet_allergens({"diet": "eggetarian"}, dish)[0]
    assert not validate_diet_allergens({"diet": "jain"}, dish)[0]
    assert not validate_diet_allergens({"allergens": ["groundnuts"]}, {**dish, "allergens": ["peanut"]})[0]
    assert not validate_diet_allergens({"allergens": ["peanut"]}, {**dish, "allergens": None})[0]


def test_allergen_synonyms_match_catalogue_labels():
    dish = {"veg_type": "veg", "jain_friendly": True, "allergens": ["dairy", "gluten", "shellfish"]}
    assert not validate_diet_allergens({"allergens": ["lactose"]}, dish)[0]
    assert not validate_diet_allergens({"allergens": ["wheat"]}, dish)[0]
    assert not validate_diet_allergens({"allergens": ["shrimp"]}, dish)[0]
