"""Name normalisation, venue type and cuisine mapping."""
from __future__ import annotations

import math
import re
import unicodedata

STOP = {"restaurant", "restaurante", "ristorante", "restaurang", "resturant", "alesund", "aalesund",
        "as", "ans", "da", "the", "og", "and", "avd", "ålesund", "norway", "norge", "bistro"}

FOOD_WORDS = ["restaurant", "cafe", "café", "coffee", "espresso", "bar", "pub", "bakery", "pizza", "sushi",
              "food", "takeaway", "take away", "bistro", "grill", "diner", "kebab", "burger", "hamburger",
              "brewery", "brewpub", "ice cream", "dessert", "deli", "tea house", "buffet", "steak", "seafood",
              "gastropub", "wine", "cocktail", "sandwich", "noodle", "ramen", "tapas", "taco", "bagel",
              "patisserie", "pastry", "brasserie", "juice", "chicken", "gyro", "falafel", "doughnut", "donut", "waffle",
              "brunch", "breakfast", "lunch", "dining", "eatery", "canteen", "cafeteria", "chocolate",
              "smoothie", "poke", "dumpling", "beer", "tavern", "lounge", "fish and chips", "hot dog"]
NOT_FOOD = ["hotel", "gas station", "grocery", "supermarket", "convenience store", "caterer", "catering",
            "event venue", "lodging", "store", "shop", "night club", "nightclub", "wholesaler", "supplier",
            "hostel", "museum", "cinema", "bowling", "golf", "school", "church", "spa", "gym", "farm",
            "food bank", "factory", "manufacturer", "producer", "service",
            # seen in Trondheim: a student society, a make-up clinic with an "eyebrow bar", an art centre
            "union", "organization", "association", "clinic", "salon", "gallery", "art center",
            "bed & breakfast", "guest house", "university", "college", "library"]
FOOD_SHOPS = ["coffee shop", "ice cream shop", "sandwich shop", "pastry shop", "dessert shop",
              "donut shop", "juice shop", "tea shop", "cake shop", "chocolate shop", "bagel shop",
              "bubble tea", "kebab shop"]

TYPE_RULES = [  # first match wins, checked against lower-cased categories
    ("bakery", ["bakery", "patisserie", "pastry", "cake shop", "bagel", "donut", "doughnut"]),
    ("cafe", ["cafe", "café", "coffee", "espresso", "tea house", "tea shop", "brunch", "breakfast"]),
    ("bar", ["bar", "pub", "brewery", "brewpub", "beer", "wine", "cocktail", "tavern", "lounge", "gastropub"]),
    ("fast_food", ["fast food", "takeaway", "take away", "kebab", "burger", "hamburger", "hot dog", "pizza delivery",
                   "chicken", "gyro", "falafel", "fish and chips", "meal takeaway", "food court"]),
    ("dessert", ["ice cream", "dessert", "chocolate", "waffle", "juice", "smoothie", "bubble tea"]),
    ("restaurant", ["restaurant", "bistro", "grill", "diner", "steak", "seafood", "sushi", "dining", "buffet",
                    "eatery", "tapas", "ramen", "noodle", "pizza", "taco", "dumpling", "poke"]),
]

CUISINE_RULES = {
    "pizza": ["pizza", "pizzeria"], "sushi": ["sushi"], "japanese": ["japanese", "ramen", "izakaya"],
    "asian": ["asian", "chinese", "thai", "vietnamese", "korean", "indonesian", "malaysian", "japanese", "sushi", "wok",
              "noodle", "dumpling", "poke"],
    "chinese": ["chinese", "dim sum"], "thai": ["thai"], "vietnamese": ["vietnamese", "pho"],
    "indian": ["indian", "nepalese", "tandoor", "curry", "pakistani"], "italian": ["italian", "pasta", "trattoria"],
    "burger": ["burger", "hamburger"], "seafood": ["seafood", "fish", "sjømat", "oyster"],
    "norwegian": ["norwegian", "scandinavian", "nordic"], "mexican": ["mexican", "taco", "burrito", "tex-mex"],
    "middle_eastern": ["middle eastern", "lebanese", "turkish", "kebab", "falafel", "gyro", "greek", "mediterranean",
                       "persian", "syrian"],
    "steak": ["steak", "grill", "barbecue", "bbq"], "american": ["american", "diner"],
    "vegetarian": ["vegetarian", "vegan"], "chicken": ["chicken", "wings"], "brunch": ["brunch", "breakfast"],
    "french": ["french", "bistro"], "spanish": ["spanish", "tapas"], "coffee": ["coffee", "espresso", "cafe", "café"],
    "bakery": ["bakery", "pastry", "patisserie", "bakeri"], "dessert": ["ice cream", "dessert", "chocolate", "is"],
}


def norm_name(s: str) -> str:
    s = (s or "").lower().replace("å", "a").replace("æ", "ae").replace("ø", "o")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    toks = [t for t in s.split() if t not in STOP]
    return " ".join(toks) or s.strip()


def haversine_m(lat1, lon1, lat2, lon2) -> float:
    if None in (lat1, lon1, lat2, lon2):
        return float("inf")
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def is_food_place(categories: list[str], name: str = "") -> bool:
    cats = [c.lower() for c in categories if c]
    if not cats:
        return False
    if "hotel" in name.lower() and any("hotel" in c for c in cats):
        return False  # a hotel's own listing: its reviews are about the stay, not the bar
    primary = cats[0]
    if any(fs in primary for fs in FOOD_SHOPS):
        return True
    if any(w in primary for w in NOT_FOOD):
        return False
    return any(w in c for c in cats for w in FOOD_WORDS)


def venue_type(categories: list[str]) -> str:
    cats = [c.lower() for c in categories if c]
    for primary_only in (True, False):
        pool = cats[:1] if primary_only else cats
        for t, words in TYPE_RULES:
            if any(w in c for c in pool for w in words):
                return t
    return "restaurant"


def cuisines(categories: list[str]) -> list[str]:
    text = " | ".join(c.lower() for c in categories if c)
    out = []
    for cu, words in CUISINE_RULES.items():
        if any(re.search(r"\b" + re.escape(w) + r"\b", text) for w in words):
            out.append(cu)
    return out
