"""Tripadvisor via Apify's maxcopell/tripadvisor (about $0.005 per restaurant)."""
from __future__ import annotations

from . import apify

ACTOR = "maxcopell~tripadvisor"
PRICE = {"$": 1, "$$ - $$$": 2.5, "$$$$": 4}


def build_payload(city: dict) -> dict:
    return {"startUrls": [{"url": city["tripadvisor_url"]}], "maxItemsPerQuery": city.get("tripadvisor_max", 400),
            "includeRestaurants": True, "includeHotels": False, "includeAttractions": False,
            "includeTags": True, "language": "en", "currency": "NOK"}


def parse(items: list) -> list[dict]:
    out, seen = [], set()
    for x in items:
        if x.get("type") != "RESTAURANT" or x.get("id") in seen:
            continue
        seen.add(x.get("id"))
        h = x.get("ratingHistogram") or {}
        hist = [h.get(f"count{i}", 0) for i in range(1, 6)]
        aspects = {c["categoryName"].lower(): c["score"] for c in (x.get("categoryReviewScores") or [])
                   if c.get("score")}
        out.append({
            "source": "tripadvisor", "source_id": str(x["id"]), "name": x.get("name"),
            "lat": x.get("latitude"), "lon": x.get("longitude"), "address": x.get("localAddress") or x.get("address"),
            "rating": x.get("rating"), "scale": 5, "count": x.get("numberOfReviews") or 0,
            "hist": hist if sum(hist) else None, "url": x.get("webUrl"),
            "categories": (x.get("cuisines") or []) + (x.get("establishmentTypes") or []),
            "price": PRICE.get(x.get("priceLevel")),
            "closed": bool(x.get("isClosed") or x.get("isLongClosed")),
            "aspects": aspects,
            "extra": {"ranking": x.get("rankingString"), "award": x.get("travelerChoiceAward"),
                      "image": x.get("image"), "website": x.get("website")},
        })
    return out


def collect(city: dict, settings: dict, log=print, budget_usd: float = 1.5) -> tuple[list, float]:
    items, cost = apify.run_actor(ACTOR, build_payload(city), settings["apify_token"], budget_usd, log)
    return parse(items), cost
