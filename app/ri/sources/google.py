"""Google Maps via Apify's compass/crawler-google-places (about $0.004 per place)."""
from __future__ import annotations

import re

from . import apify

ACTOR = "compass~crawler-google-places"
# "coffee" was dropped: in Ålesund a third of its hits were shops and roasters.
SEARCHES = ["restaurant", "cafe", "bar", "fast food", "bakery", "pizza"]
PRICE_PER_PLACE = 0.004   # Apify free tier; paid tiers are cheaper


def build_payload(city: dict, per_search: int = 250, place_ids: list | None = None) -> dict:
    """Discovery searches the city (a polygon with a fixed zoom if the preset has one,
    which finds more small places); refresh re-reads known places by id, which is
    cheaper because nothing outside the food filter is paid for again."""
    base = {"language": "en", "skipClosedPlaces": False}
    if place_ids:
        return {**base, "placeIds": place_ids, "maxCrawledPlacesPerSearch": 1}
    out = {**base, "searchStringsArray": city.get("google_searches", SEARCHES),
           "maxCrawledPlacesPerSearch": per_search}
    if city.get("google_polygon"):
        out["customGeolocation"] = {"type": "Polygon", "coordinates": [city["google_polygon"]]}
        out["zoom"] = city.get("google_zoom", 15)
    else:
        out["locationQuery"] = city["google_location"]
    return out


def _price(p):
    """'kr 200–300' / '$$' / 'NOK 100–200' -> tier 1..4."""
    if not p:
        return None
    if set(p) <= set("$"):
        return len(p)
    nums = [int(n) for n in re.findall(r"\d+", p.replace(" ", ""))]
    if not nums:
        return None
    hi = max(nums)
    return 1 if hi <= 150 else 2 if hi <= 300 else 3 if hi <= 600 else 4


def parse(items: list) -> list[dict]:
    out, seen = [], set()
    for x in items:
        pid = x.get("placeId")
        if not pid or pid in seen or x.get("isAdvertisement"):
            continue
        seen.add(pid)
        d = x.get("reviewsDistribution") or {}
        hist = [d.get(k, 0) for k in ("oneStar", "twoStar", "threeStar", "fourStar", "fiveStar")]
        loc = x.get("location") or {}
        out.append({
            "source": "google", "source_id": pid, "name": x.get("title"),
            "lat": loc.get("lat"), "lon": loc.get("lng"), "address": x.get("address"),
            "rating": x.get("totalScore"), "scale": 5, "count": x.get("reviewsCount") or 0,
            "hist": hist if sum(hist) else None, "url": x.get("url"),
            "categories": x.get("categories") or ([x["categoryName"]] if x.get("categoryName") else []),
            "price": _price(x.get("price")),
            "closed": bool(x.get("permanentlyClosed")),
            "aspects": {},
            "extra": {"temporarily_closed": bool(x.get("temporarilyClosed")),
                      "price_text": x.get("price"), "website": x.get("website"),
                      "image": x.get("imageUrl"), "city": x.get("city"),
                      "opening_hours": x.get("openingHours")},
        })
    return out


def collect(city: dict, settings: dict, log=print, budget_usd: float = 2.5,
            place_ids: list | None = None) -> tuple[list, float]:
    if place_ids:
        log(f"  google: refreshing {len(place_ids)} known places")
    items, cost = apify.run_actor(ACTOR, build_payload(city, place_ids=place_ids),
                                  settings["apify_token"], budget_usd, log)
    return parse(items), cost
