"""Stage 2: Deterministic Python rule-based transaction classifier."""

from __future__ import annotations

from difflib import SequenceMatcher
import re
from typing import Any

from app.services.extractor import normalize_merchant_key

CATEGORIES_CATALOG: dict[str, list[str]] = {
    "Food & Dining": [
        "Biryani & Rice Dishes",
        "South Indian & Tiffin",
        "Coffee & Tea",
        "Restaurants",
        "Fast Food",
        "Bakery & Desserts",
        "Delivery",
        "General",
    ],
    "Groceries": [
        "Products & Fresh",
        "Dairy & Bakery",
        "Meat & Seafood",
        "Staples & Pantry",
        "Supermarket",
        "Organic & Specialty",
        "Warehouse Club",
        "General",
    ],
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
    "kfc": ("Food & Dining", "Fast Food"),
    "dominos": ("Food & Dining", "Delivery"),
    "pizza hut": ("Food & Dining", "Restaurants"),
    "saravana bhavan": ("Food & Dining", "Restaurants"),
    "a2b": ("Food & Dining", "Restaurants"),
    "murugan idli": ("Food & Dining", "Restaurants"),
    "whole foods": ("Groceries", "Organic & Specialty"),
    "whole foods market": ("Groceries", "Organic & Specialty"),
    "trader joes": ("Groceries", "Supermarket"),
    "walmart": ("Groceries", "Supermarket"),
    "kroger": ("Groceries", "Supermarket"),
    "safeway": ("Groceries", "Supermarket"),
    "aldi": ("Groceries", "Supermarket"),
    "costco": ("Groceries", "Warehouse Club"),
    "bigbasket": ("Groceries", "Supermarket"),
    "blinkit": ("Groceries", "Supermarket"),
    "zepto": ("Groceries", "Supermarket"),
    "instamart": ("Groceries", "Supermarket"),
    "dmart": ("Groceries", "Supermarket"),
    "reliance smart": ("Groceries", "Supermarket"),
    "uber": ("Transportation", "Rideshare"),
    "lyft": ("Transportation", "Rideshare"),
    "ola": ("Transportation", "Rideshare"),
    "rapido": ("Transportation", "Rideshare"),
    "irctc": ("Travel", "Flights"),
    "redbus": ("Transportation", "Public Transit"),
    "shell": ("Transportation", "Fuel & Gas"),
    "chevron": ("Transportation", "Fuel & Gas"),
    "exxon": ("Transportation", "Fuel & Gas"),
    "bp": ("Transportation", "Fuel & Gas"),
    "amazon": ("Shopping", "Online Retail"),
    "flipkart": ("Shopping", "Online Retail"),
    "myntra": ("Shopping", "Clothing & Apparel"),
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
    "bookmyshow": ("Entertainment", "Movies & Events"),
    "pvr": ("Entertainment", "Movies & Events"),
    "inox": ("Entertainment", "Movies & Events"),
    "cvs": ("Healthcare", "Pharmacy"),
    "walgreens": ("Healthcare", "Pharmacy"),
    "rite aid": ("Healthcare", "Pharmacy"),
    "apollo": ("Healthcare", "Pharmacy"),
    "medplus": ("Healthcare", "Pharmacy"),
    "pharmeasy": ("Healthcare", "Pharmacy"),
    "1mg": ("Healthcare", "Pharmacy"),
    "att": ("Housing & Utilities", "Internet & Phone"),
    "verizon": ("Housing & Utilities", "Internet & Phone"),
    "t mobile": ("Housing & Utilities", "Internet & Phone"),
    "comcast": ("Housing & Utilities", "Internet & Phone"),
    "jio": ("Housing & Utilities", "Internet & Phone"),
    "airtel": ("Housing & Utilities", "Internet & Phone"),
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
    (("salary", "payroll", "paycheck", "direct deposit", "wages", "stipend", "சம்பளம்", "வருமானம்", "sambalam"), "Salary & Income", "Payroll", "income", 0.88),
    (("freelance", "consulting", "client payment", "invoice paid", "gig"), "Salary & Income", "Freelance", "income", 0.84),
    (("dividend", "interest", "interest earned", "yield", "rental income"), "Salary & Income", "Dividends", "income", 0.84),
    (("refund", "cashback", "reimbursement", "reward", "ரீபண்ட்"), "Salary & Income", "Refund", "income", 0.82),
    (("bonus", "commission", "incentive", "allowance", "pocket money", "போனஸ்"), "Salary & Income", "Bonus", "income", 0.82),
    (
        (
            "biryani",
            "briyani",
            "biriyani",
            "dum biryani",
            "chicken biryani",
            "mutton biryani",
            "egg biryani",
            "veg biryani",
            "fried rice",
            "chicken fried rice",
            "egg fried rice",
            "veg fried rice",
            "chicken rice",
            "egg rice",
            "schezwan rice",
            "pulao",
            "pulav",
            "kuska",
            "khuska",
            "mandi",
            "curd rice",
            "lemon rice",
            "tomato rice",
            "tamarind rice",
            "sambar rice",
            "variety rice",
            "jeera rice",
            "ghee rice",
            "kothu parotta",
            "kothu",
            "பிரியாணி",
            "ஃப்ரைடு ரைஸ்",
        ),
        "Food & Dining",
        "Biryani & Rice Dishes",
        "expense",
        0.85,
    ),
    (
        (
            "dosa",
            "masala dosa",
            "plain dosa",
            "ghee roast",
            "rava dosa",
            "idli",
            "idly",
            "pongal",
            "ven pongal",
            "vada",
            "medu vada",
            "masala vada",
            "poori",
            "puri",
            "parotta",
            "parota",
            "porotta",
            "appam",
            "idiyappam",
            "uttapam",
            "uthappam",
            "paniyaram",
            "upma",
            "chapati",
            "chapathi",
            "roti",
            "naan",
            "butter naan",
            "paratha",
            "aloo paratha",
            "kulcha",
            "phulka",
            "thali",
            "meals",
            "full meals",
            "mini meals",
            "tiffin",
            "sambar",
            "rasam",
            "korma",
            "kurma",
            "chutney",
            "தோசை",
            "இட்லி",
            "பரோட்டா",
            "பொங்கல்",
            "பூரி",
            "சப்பாத்தி",
            "சாப்பாடு",
        ),
        "Food & Dining",
        "South Indian & Tiffin",
        "expense",
        0.84,
    ),
    (
        (
            "burger",
            "pizza",
            "sandwich",
            "shawarma",
            "momos",
            "momo",
            "noodles",
            "hakka noodles",
            "maggi",
            "pasta",
            "fries",
            "french fries",
            "fried chicken",
            "grill chicken",
            "grilled chicken",
            "tandoori",
            "alfaham",
            "kebab",
            "kabab",
            "tikka",
            "paneer tikka",
            "paneer butter masala",
            "chicken 65",
            "chilli chicken",
            "manchurian",
            "gobi manchurian",
            "wrap",
            "wraps",
            "roll",
            "egg roll",
            "chicken roll",
            "frankie",
            "puff",
            "puffs",
            "samosa",
            "bajji",
            "bonda",
            "pakora",
            "pakoda",
            "pani puri",
            "bhel puri",
            "masala puri",
            "pav bhaji",
            "chole bhature",
            "chaat",
            "taco",
            "hot dog",
            "nuggets",
            "wings",
        ),
        "Food & Dining",
        "Fast Food",
        "expense",
        0.83,
    ),
    (
        (
            "cake",
            "pastry",
            "donut",
            "doughnut",
            "croissant",
            "muffin",
            "cupcake",
            "cookie",
            "cookies",
            "biscuit",
            "biscuits",
            "brownie",
            "ice cream",
            "sundae",
            "falooda",
            "kulfi",
            "gulab jamun",
            "rasmalai",
            "jalebi",
            "laddu",
            "ladoo",
            "halwa",
            "mysore pak",
            "payasam",
            "kheer",
            "dessert",
            "sweet",
            "sweets",
            "chocolate",
            "bakery",
            "பாயசம்",
            "கேக்",
            "ஸ்வீட்",
        ),
        "Food & Dining",
        "Bakery & Desserts",
        "expense",
        0.82,
    ),
    (
        (
            "coffee",
            "filter coffee",
            "latte",
            "cappuccino",
            "espresso",
            "americano",
            "cold coffee",
            "tea",
            "masala tea",
            "chai",
            "ginger tea",
            "lemon tea",
            "green tea",
            "matcha",
            "milkshake",
            "thickshake",
            "smoothie",
            "juice",
            "fresh juice",
            "sugarcane juice",
            "lassi",
            "buttermilk",
            "badam milk",
            "rose milk",
            "jigarthanda",
            "soda",
            "cool drink",
            "soft drink",
            "cafe",
            "காபி",
            "டீ",
            "தேநீர்",
            "ஜூஸ்",
        ),
        "Food & Dining",
        "Coffee & Tea",
        "expense",
        0.82,
    ),
    (
        (
            "lunch",
            "dinner",
            "breakfast",
            "brunch",
            "supper",
            "snacks",
            "snack",
            "restaurant",
            "hotel",
            "canteen",
            "mess",
            "dhaba",
            "buffet",
            "food",
            "meal",
            "curry",
            "gravy",
            "soup",
            "starter",
            "sushi",
            "steak",
            "salad bowl",
            "உணவு",
            "ஹோட்டல்",
        ),
        "Food & Dining",
        "Restaurants",
        "expense",
        0.80,
    ),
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
            "eggplant",
            "okra",
            "ladies finger",
            "ginger",
            "garlic",
            "tomato",
            "tomatoes",
            "potato",
            "potatoes",
            "onion",
            "onions",
            "shallots",
            "cucumber",
            "capsicum",
            "cauliflower",
            "mushroom",
            "peas",
            "corn",
            "beetroot",
            "radish",
            "pumpkin",
            "drumstick",
            "lemon",
            "lime",
            "apple",
            "apples",
            "banana",
            "bananas",
            "orange",
            "oranges",
            "mango",
            "mangoes",
            "grapes",
            "watermelon",
            "papaya",
            "pineapple",
            "pomegranate",
            "guava",
            "strawberry",
            "coconut",
            "coriander",
            "curry leaves",
            "mint",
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
            "பீட்ரூட்",
            "மாம்பழம்",
            "தேங்காய்",
            "கொத்தமல்லி",
            "கருவேப்பிலை",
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
            "milk",
            "curd",
            "yogurt",
            "butter",
            "ghee",
            "cheese",
            "paneer",
            "cream",
            "bread",
            "bun",
            "pav",
            "egg",
            "eggs",
            "பால்",
            "தயிர்",
            "நெய்",
            "முட்டை",
            "பிரெட்",
        ),
        "Groceries",
        "Dairy & Bakery",
        "expense",
        0.83,
    ),
    (
        (
            "chicken",
            "mutton",
            "lamb",
            "beef",
            "pork",
            "fish",
            "prawn",
            "prawns",
            "shrimp",
            "crab",
            "seafood",
            "meat",
            "மீன்",
            "சிக்கன்",
            "மட்டன்",
            "இறால்",
        ),
        "Groceries",
        "Meat & Seafood",
        "expense",
        0.83,
    ),
    (
        (
            "rice",
            "basmati",
            "wheat",
            "atta",
            "flour",
            "maida",
            "rava",
            "sooji",
            "dal",
            "toor dal",
            "urad dal",
            "moong dal",
            "lentils",
            "gram",
            "sugar",
            "jaggery",
            "salt",
            "oil",
            "cooking oil",
            "sunflower oil",
            "gingelly oil",
            "coconut oil",
            "masala",
            "spices",
            "turmeric",
            "chili powder",
            "pepper",
            "cumin",
            "tamarind",
            "oats",
            "cereal",
            "honey",
            "jam",
            "ketchup",
            "sauce",
            "pickle",
            "dry fruits",
            "almonds",
            "cashew",
            "அரிசி",
            "சர்க்கரை",
            "எண்ணெய்",
            "உப்பு",
            "பருப்பு",
            "மசாலா",
            "மாவு",
        ),
        "Groceries",
        "Staples & Pantry",
        "expense",
        0.82,
    ),
    (
        (
            "grocery",
            "groceries",
            "supermarket",
            "provisions",
            "ration",
            "soap",
            "shampoo",
            "conditioner",
            "toothpaste",
            "toothbrush",
            "detergent",
            "surf",
            "dishwash",
            "cleaner",
            "tissue",
            "napkin",
            "மளிகை",
            "சூப்பர்மார்க்கெட்",
            "சோப்பு",
            "maligai",
        ),
        "Groceries",
        "Supermarket",
        "expense",
        0.82,
    ),
    (("gas", "fuel", "petrol", "diesel", "gasoline", "cng", "ev charging", "பெட்ரோல்", "டீசல்"), "Transportation", "Fuel & Gas", "expense", 0.81),
    (("uber", "lyft", "ola", "rapido", "taxi", "cab", "auto", "rickshaw", "bike taxi", "ஆட்டோ", "கேப்"), "Transportation", "Rideshare", "expense", 0.81),
    (("metro", "subway", "train", "railway", "local train", "bus", "tram", "ferry", "parking", "toll", "fastag", "metro card", "பஸ்", "பேருந்து", "ரயில்", "மெட்ரோ", "டோல்"), "Transportation", "Public Transit", "expense", 0.80),
    (("rent", "house rent", "room rent", "pg rent", "hostel fee", "mortgage", "lease", "maintenance", "apartment", "வாடகை", "வீட்டு வாடகை"), "Housing & Utilities", "Rent & Mortgage", "expense", 0.85),
    (("electric", "electricity", "power bill", "eb bill", "current bill", "gas cylinder", "lpg", "indane", "hp gas", "bharat gas", "utility", "utilities", "மின்சாரம்", "கரண்ட்", "சிலிண்டர்"), "Housing & Utilities", "Electricity & Gas", "expense", 0.82),
    (("internet", "wifi", "broadband", "fiber", "phone bill", "mobile recharge", "recharge", "postpaid", "prepaid", "dth", "sim", "இன்டர்நெட்", "ரீசார்ஜ்"), "Housing & Utilities", "Internet & Phone", "expense", 0.82),
    (("water bill", "water can", "drinking water", "can water", "metro water", "தண்ணீர்", "வாட்டர் கேன்"), "Housing & Utilities", "Water", "expense", 0.82),
    (("pharmacy", "medical", "medicals", "medicine", "tablet", "tablets", "syrup", "ointment", "bandage", "first aid", "prescription", "vitamin", "supplements", "மருந்து", "பார்மசி"), "Healthcare", "Pharmacy", "expense", 0.82),
    (("doctor", "clinic", "hospital", "consultation", "checkup", "lab test", "blood test", "scan", "xray", "mri", "therapy", "மருத்துவமனை", "டாக்டர்"), "Healthcare", "Doctor & Clinic", "expense", 0.82),
    (("dental", "dentist", "optical", "spectacles", "glasses", "lens", "optician"), "Healthcare", "Dental & Vision", "expense", 0.81),
    (("netflix", "spotify", "prime video", "hotstar", "disney", "youtube premium", "subscription", "ott"), "Entertainment", "Streaming", "expense", 0.80),
    (("movie", "cinema", "theatre", "concert", "event", "ticket", "popcorn", "show", "சினிமா", "படம்"), "Entertainment", "Movies & Events", "expense", 0.79),
    (("game", "games", "gaming", "playstation", "xbox", "nintendo", "ps5"), "Entertainment", "Gaming", "expense", 0.79),
    (("flight", "airline", "airfare", "boarding", "airport", "luggage", "visa", "விமானம்"), "Travel", "Flights", "expense", 0.81),
    (("hotel stay", "lodging", "resort", "oyo", "airbnb", "homestay", "villa", "hostel stay"), "Travel", "Hotels & Lodging", "expense", 0.80),
    (("car rental", "bike rental", "self drive", "zoomcar"), "Travel", "Car Rental", "expense", 0.80),
    (("gym", "fitness", "workout", "yoga", "protein", "swimming", "badminton", "turf", "sports", "ஜிம்"), "Personal Care", "Fitness & Gym", "expense", 0.79),
    (("haircut", "salon", "barber", "shave", "trim", "facial", "spa", "massage", "parlour", "parlor", "skincare", "sunscreen", "perfume", "deodorant", "cosmetics"), "Personal Care", "Salon & Spa", "expense", 0.79),
    (("course", "tuition", "fees", "college fee", "school fee", "exam fee", "certification", "workshop", "bootcamp", "coaching", "seminar"), "Education", "Courses & Tuition", "expense", 0.80),
    (("book", "books", "textbook", "notebook", "stationery", "pen", "pencil", "printout", "xerox", "photocopy", "புத்தகம்"), "Education", "Books & Supplies", "expense", 0.79),
    (("shirt", "tshirt", "t-shirt", "jeans", "pants", "trousers", "kurti", "saree", "dress", "skirt", "jacket", "hoodie", "shoes", "sneakers", "sandals", "slippers", "chappal", "socks", "clothes", "apparel", "துணி", "சட்டை", "சேலை", "ஷூ"), "Shopping", "Clothing & Apparel", "expense", 0.79),
    (("laptop", "phone", "mobile", "smartphone", "tablet", "ipad", "headphones", "earphones", "airpods", "earbuds", "charger", "cable", "powerbank", "keyboard", "mouse", "monitor", "tv", "speaker", "camera", "electronics", "watch", "smartwatch"), "Shopping", "Electronics", "expense", 0.79),
    (("furniture", "chair", "table", "desk", "bed", "mattress", "pillow", "bedsheet", "curtain", "kitchenware", "utensils", "bottle", "flask", "lamp", "fan", "mixer", "fridge"), "Shopping", "Home Goods", "expense", 0.78),
    (("shopping", "gift", "bag", "backpack", "wallet", "sunglasses", "ஷாப்பிங்"), "Shopping", "Online Retail", "expense", 0.75),
]


def _keyword_matches(kw: str, haystack: str) -> bool:
    """Match English keywords on word boundaries and non-ASCII/Tamil keywords on whitespace/punctuation."""
    if kw.isascii():
        return bool(re.search(rf"\b{re.escape(kw)}\b", haystack))
    return bool(re.search(rf"(?:^|[\s,.;:!?()\"']){re.escape(kw)}(?:$|[\s,.;:!?()\"'])", haystack))


def _fuzzy_keyword_matches(keywords: tuple[str, ...], tokens: list[str]) -> tuple[str, str] | None:
    """Match slight spelling mistakes (e.g. briyani -> biryani) against single-word English keywords."""
    for kw in keywords:
        if not kw.isascii() or " " in kw or len(kw) < 5:
            continue
        for tok in tokens:
            if tok[0] != kw[0] and abs(len(tok) - len(kw)) > 1:
                continue
            if SequenceMatcher(None, tok, kw).ratio() >= 0.82:
                return kw, tok
    return None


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

    # 5b. Fuzzy keyword match for minor spelling variations (e.g. briyani -> biryani)
    tokens = re.findall(r"[a-z]{4,}", combined)
    if tokens:
        for keywords, cat, sub, rule_tx_type, conf in DEFAULT_KEYWORD_RULES:
            if rule_tx_type != tx_type:
                continue
            fuzzy = _fuzzy_keyword_matches(keywords, tokens)
            if fuzzy:
                kw, tok = fuzzy
                return {
                    "category": cat,
                    "subcategory": sub,
                    "confidence": max(0.72, round(conf - 0.06, 2)),
                    "classification_source": "keyword_rule",
                    "matched_rule": f"Fuzzy keyword: {kw} (~{tok})",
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
