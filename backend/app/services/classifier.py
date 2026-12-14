"""Stage 2: Deterministic Python rule-based transaction classifier."""

from __future__ import annotations

import re
from typing import Any

from app.services.extractor import normalize_merchant_key

CATEGORIES_CATALOG: dict[str, list[str]] = {
    "Food & Dining": ["Coffee & Tea", "Restaurants", "Fast Food", "Delivery", "General"],
    "Groceries": ["Products & Fresh", "Supermarket", "Organic & Specialty", "Warehouse Club", "General"],
    "Transportation": ["Rideshare", "Public Transit", "Fuel & Gas", "Parking & Tolls", "General"],
    "Housing & Utilities": ["Rent & Mortgage", "Electricity & Gas", "Internet & Phone", "Water", "General"],
    "Shopping": ["Online Retail", "Clothing & Apparel", "Electronics", "Home Goods", "General"],
    "Entertainment": ["Streaming", "Movies & Events", "Gaming", "General"],
    "Healthcare": ["Pharmacy", "Doctor & Clinic", "Dental & Vision", "General"],
    "Travel": ["Flights", "Hotels & Lodging", "Car Rental", "General"],
    "Personal Care": ["Fitness & Gym", "Salon & Spa", "General"],
    "Education": ["Courses & Tuition", "Books & Supplies", "General"],
    "Salary & Income": ["Payroll", "Freelance", "Bonus", "Dividends", "Refund", "General"],
    "Uncategorized": ["General"],
}

# Built-in curated merchant dictionary: normalized key -> (category, subcategory)
DEFAULT_MERCHANTS: dict[str, tuple[str, str]] = {
    "starbucks": ("Food & Dining", "Coffee & Tea"),
    "blue bottle": ("Food & Dining", "Coffee & Tea"),
    "dunkin": ("Food & Dining", "Coffee & Tea"),
    "peets coffee": ("Food & Dining", "Coffee & Tea"),
    "chipotle": ("Food & Dining", "Fast Food"),
    "mcdonalds": ("Food & Dining", "Fast Food"),
    "sweetgreen": ("Food & Dining", "Restaurants"),
    "panera bread": ("Food & Dining", "Restaurants"),
    "doordash": ("Food & Dining", "Delivery"),
    "ubereats": ("Food & Dining", "Delivery"),
    "swiggy": ("Food & Dining", "Delivery"),
    "zomato": ("Food & Dining", "Delivery"),
    "whole foods": ("Groceries", "Organic & Specialty"),
    "whole foods market": ("Groceries", "Organic & Specialty"),
    "trader joes": ("Groceries", "Supermarket"),
    "walmart": ("Groceries", "Supermarket"),
    "kroger": ("Groceries", "Supermarket"),
    "safeway": ("Groceries", "Supermarket"),
    "aldi": ("Groceries", "Supermarket"),
    "costco": ("Groceries", "Warehouse Club"),
    "uber": ("Transportation", "Rideshare"),
    "lyft": ("Transportation", "Rideshare"),
    "ola": ("Transportation", "Rideshare"),
    "shell": ("Transportation", "Fuel & Gas"),
    "chevron": ("Transportation", "Fuel & Gas"),
    "exxon": ("Transportation", "Fuel & Gas"),
    "bp": ("Transportation", "Fuel & Gas"),
    "amazon": ("Shopping", "Online Retail"),
    "target": ("Shopping", "Home Goods"),
    "apple": ("Shopping", "Electronics"),
    "best buy": ("Shopping", "Electronics"),
    "ikea": ("Shopping", "Home Goods"),
    "netflix": ("Entertainment", "Streaming"),
    "spotify": ("Entertainment", "Streaming"),
    "hulu": ("Entertainment", "Streaming"),
    "disney": ("Entertainment", "Streaming"),
    "steam": ("Entertainment", "Gaming"),
    "amc": ("Entertainment", "Movies & Events"),
    "cvs": ("Healthcare", "Pharmacy"),
    "walgreens": ("Healthcare", "Pharmacy"),
    "rite aid": ("Healthcare", "Pharmacy"),
    "att": ("Housing & Utilities", "Internet & Phone"),
    "verizon": ("Housing & Utilities", "Internet & Phone"),
    "t mobile": ("Housing & Utilities", "Internet & Phone"),
    "comcast": ("Housing & Utilities", "Internet & Phone"),
    "conedison": ("Housing & Utilities", "Electricity & Gas"),
    "airbnb": ("Travel", "Hotels & Lodging"),
    "marriott": ("Travel", "Hotels & Lodging"),
    "hilton": ("Travel", "Hotels & Lodging"),
    "delta": ("Travel", "Flights"),
    "united": ("Travel", "Flights"),
    "planet fitness": ("Personal Care", "Fitness & Gym"),
    "equinox": ("Personal Care", "Fitness & Gym"),
    "coursera": ("Education", "Courses & Tuition"),
    "udemy": ("Education", "Courses & Tuition"),
}

# Built-in keyword rules: (keywords, category, subcategory, tx_type_filter, confidence)
DEFAULT_KEYWORD_RULES: list[tuple[tuple[str, ...], str, str, str, float]] = [
    (("salary", "payroll", "paycheck", "direct deposit", "wages", "சம்பளம்", "வருமானம்", "sambalam"), "Salary & Income", "Payroll", "income", 0.88),
    (("freelance", "consulting", "client payment", "invoice paid"), "Salary & Income", "Freelance", "income", 0.84),
    (("dividend", "interest", "yield"), "Salary & Income", "Dividends", "income", 0.84),
    (("refund", "cashback", "reimbursement", "ரீபண்ட்"), "Salary & Income", "Refund", "income", 0.82),
    (("bonus", "commission", "போனஸ்"), "Salary & Income", "Bonus", "income", 0.82),
    (("coffee", "latte", "espresso", "cafe", "tea", "chai", "matcha", "bakery", "காபி", "டீ", "தேநீர்"), "Food & Dining", "Coffee & Tea", "expense", 0.82),
    (("lunch", "dinner", "breakfast", "restaurant", "burger", "pizza", "sushi", "meal", "biryani", "dosa", "idli", "சாப்பாடு", "உணவு", "பிரியாணி", "தோசை", "இட்லி", "ஹோட்டல்"), "Food & Dining", "Restaurants", "expense", 0.80),
    (
        (
            "produce",
            "vegetable",
            "vegetables",
            "veggies",
            "fruit",
            "fruits",
            "carrot",
            "carrots",
            "beans",
            "cabbage",
            "brinjal",
            "okra",
            "ginger",
            "garlic",
            "tomato",
            "tomatoes",
            "potato",
            "potatoes",
            "onion",
            "onions",
            "apple",
            "apples",
            "banana",
            "bananas",
            "orange",
            "oranges",
            "salad",
            "lettuce",
            "spinach",
            "broccoli",
            "கேரட்",
            "பீன்ஸ்",
            "முட்டைகோஸ்",
            "கத்திரிக்காய்",
            "வெண்டைக்காய்",
            "இஞ்சி",
            "பூண்டு",
            "தக்காளி",
            "உருளைக்கிழங்கு",
            "வெங்காயம்",
            "காய்கறி",
            "காய்கறிகள்",
            "பழம்",
            "பழங்கள்",
            "ஆப்பிள்",
            "வாழைப்பழம்",
            "கீரை",
        ),
        "Groceries",
        "Products & Fresh",
        "expense",
        0.85,
    ),
    (
        (
            "grocery",
            "groceries",
            "supermarket",
            "milk",
            "bread",
            "egg",
            "eggs",
            "cheese",
            "butter",
            "rice",
            "pasta",
            "chicken",
            "beef",
            "fish",
            "yogurt",
            "sugar",
            "flour",
            "மளிகை",
            "பால்",
            "அரிசி",
            "முட்டை",
            "சர்க்கரை",
            "எண்ணெய்",
            "மீன்",
            "சூப்பர்மார்க்கெட்",
            "maligai",
        ),
        "Groceries",
        "Supermarket",
        "expense",
        0.82,
    ),
    (("gas", "fuel", "petrol", "diesel", "gasoline", "பெட்ரோல்", "டீசல்"), "Transportation", "Fuel & Gas", "expense", 0.81),
    (("uber", "lyft", "taxi", "cab", "auto", "rickshaw", "metro", "subway", "train", "bus", "parking", "toll", "ஆட்டோ", "பஸ்", "பேருந்து", "ரயில்", "மெட்ரோ", "கார்", "கேப்"), "Transportation", "Public Transit", "expense", 0.80),
    (("rent", "mortgage", "lease", "apartment", "வாடகை", "வீட்டு வாடகை"), "Housing & Utilities", "Rent & Mortgage", "expense", 0.85),
    (("electric", "electricity", "water bill", "internet", "wifi", "broadband", "phone bill", "recharge", "utility", "utilities", "மின்சாரம்", "கரண்ட்", "தண்ணீர்", "இன்டர்நெட்", "ரீசார்ஜ்"), "Housing & Utilities", "Electricity & Gas", "expense", 0.82),
    (("pharmacy", "medicine", "prescription", "doctor", "clinic", "hospital", "dental", "vitamin", "மருந்து", "மருத்துவமனை", "டாக்டர்", "பார்மசி"), "Healthcare", "Pharmacy", "expense", 0.82),
    (("netflix", "spotify", "movie", "cinema", "concert", "ticket", "subscription", "game", "சினிமா", "படம்"), "Entertainment", "Streaming", "expense", 0.78),
    (("flight", "airline", "hotel", "lodging", "airbnb", "resort", "விமானம்"), "Travel", "Flights", "expense", 0.80),
    (("gym", "fitness", "yoga", "haircut", "salon", "spa", "ஜிம்"), "Personal Care", "Fitness & Gym", "expense", 0.78),
    (("book", "course", "tuition", "textbook", "workshop", "புத்தகம்"), "Education", "Courses & Tuition", "expense", 0.78),
    (("shirt", "shoes", "clothes", "laptop", "headphones", "electronics", "furniture", "shopping", "துணி", "ஷாப்பிங்"), "Shopping", "Online Retail", "expense", 0.75),
]


def _keyword_matches(kw: str, haystack: str) -> bool:
    """Match English keywords on word boundaries and non-ASCII/Tamil keywords on whitespace/punctuation."""
    if kw.isascii():
        return bool(re.search(rf"\b{re.escape(kw)}\b", haystack))
    return bool(re.search(rf"(?:^|[\s,.;:!?()\"']){re.escape(kw)}(?:$|[\s,.;:!?()\"'])", haystack))


def _match_user_rule(rule: dict[str, Any], extracted: dict[str, Any]) -> bool:
    rule_type = rule.get("transaction_type", "any")
    if rule_type != "any" and rule_type != extracted.get("type"):
        return False

    field = rule.get("match_field", "all")
    if field == "merchant":
        haystack = extracted.get("merchant", "")
    elif field == "item":
        haystack = extracted.get("item", "")
    elif field == "description":
        haystack = extracted.get("description", "")
    else:
        haystack = " ".join(
            [
                extracted.get("merchant", ""),
                extracted.get("item", ""),
                extracted.get("description", ""),
            ]
        )

    pattern = str(rule.get("pattern") or "")
    if not pattern:
        return False

    if rule.get("is_regex"):
        try:
            return bool(re.search(pattern, haystack, flags=re.IGNORECASE))
        except re.error:
            return False
    return pattern.lower() in haystack.lower()


async def classify_transaction(
    db: Any,
    user_id: str,
    extracted: dict[str, Any],
) -> dict[str, Any]:
    """
    Stage 2: Classify a normalized transaction using strict precedence:
      1. explicit override
      2. user merchant mapping
      3. user custom rules (sorted by priority asc)
      4. default curated merchants
      5. built-in keyword rules
      6. fallback
    """
    tx_type = extracted.get("type", "expense")
    merchant_key = extracted.get("merchant_key") or normalize_merchant_key(extracted.get("merchant"))

    # 1. Explicit override
    cat_override = extracted.get("category_override")
    sub_override = extracted.get("subcategory_override")
    if cat_override:
        return {
            "category": cat_override,
            "subcategory": sub_override or "General",
            "confidence": 1.0,
            "classification_source": "override",
            "matched_rule": "Explicit category selection",
        }

    # 2. User merchant map
    if merchant_key:
        exact_map = await db["merchant_mappings"].find_one(
            {"user_id": user_id, "merchant_key": merchant_key}
        )
        if exact_map:
            return {
                "category": exact_map["category"],
                "subcategory": exact_map.get("subcategory") or "General",
                "confidence": 0.97,
                "classification_source": "user_merchant_map",
                "matched_rule": f"Merchant map: {exact_map.get('merchant_name', merchant_key)}",
            }

        # Partial substring match against user's mapped merchants
        user_maps = await db["merchant_mappings"].find({"user_id": user_id}).to_list(length=500)
        for m_doc in user_maps:
            mk = m_doc.get("merchant_key", "")
            if mk and (mk in merchant_key or merchant_key in mk):
                return {
                    "category": m_doc["category"],
                    "subcategory": m_doc.get("subcategory") or "General",
                    "confidence": 0.95,
                    "classification_source": "user_merchant_map",
                    "matched_rule": f"Merchant map: {m_doc.get('merchant_name', mk)}",
                }

    # 3. User custom rules (ordered by priority ascending; lower number = higher priority)
    user_rules = (
        await db["category_rules"]
        .find({"user_id": user_id})
        .sort("priority", 1)
        .to_list(length=500)
    )
    for rule in user_rules:
        if _match_user_rule(rule, extracted):
            return {
                "category": rule["category"],
                "subcategory": rule.get("subcategory") or "General",
                "confidence": 0.92,
                "classification_source": "user_rule",
                "matched_rule": f"Rule: {rule.get('name', rule.get('pattern'))}",
            }

    # 4. Default merchants
    if merchant_key:
        if merchant_key in DEFAULT_MERCHANTS:
            cat, sub = DEFAULT_MERCHANTS[merchant_key]
            return {
                "category": cat,
                "subcategory": sub,
                "confidence": 0.88,
                "classification_source": "default_merchant",
                "matched_rule": f"Default merchant: {merchant_key}",
            }
        for def_key, (cat, sub) in DEFAULT_MERCHANTS.items():
            if def_key in merchant_key:
                return {
                    "category": cat,
                    "subcategory": sub,
                    "confidence": 0.86,
                    "classification_source": "default_merchant",
                    "matched_rule": f"Default merchant: {def_key}",
                }

    # 5. Built-in keyword rules
    combined = " ".join(
        [
            extracted.get("merchant", ""),
            extracted.get("item", ""),
            extracted.get("description", ""),
        ]
    ).lower()

    for keywords, cat, sub, rule_tx_type, conf in DEFAULT_KEYWORD_RULES:
        if rule_tx_type != tx_type:
            continue
        for kw in keywords:
            if _keyword_matches(kw, combined):
                return {
                    "category": cat,
                    "subcategory": sub,
                    "confidence": conf,
                    "classification_source": "keyword_rule",
                    "matched_rule": f"Keyword: {kw}",
                }

    # 6. Fallback
    if tx_type == "income":
        return {
            "category": "Salary & Income",
            "subcategory": "General",
            "confidence": 0.40,
            "classification_source": "fallback",
            "matched_rule": "Default income fallback",
        }

    return {
        "category": "Uncategorized",
        "subcategory": "General",
        "confidence": 0.35,
        "classification_source": "fallback",
        "matched_rule": "Fallback category",
    }
