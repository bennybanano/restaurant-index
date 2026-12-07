"""foodora (Delivery Hero) public listing API (free). Rating 1-5 plus review_number."""
from __future__ import annotations

import time

from .. import http

URL = "https://disco.deliveryhero.io/listing/api/v1/pandora/vendors"


def parse_vendor(v: dict) -> dict:
    return {
        "source": "foodora", "source_id": v["code"], "name": v.get("name"),
        "lat": v.get("latitude"), "lon": v.get("longitude"), "address": v.get("address"),
        "rating": v.get("rating") or None, "scale": 5, "count": v.get("review_number") or 0,
        "hist": None, "url": f"https://www.foodora.no/restaurant/{v['code']}/{v.get('url_key', '')}",
        "categories": [c["name"] for c in (v.get("cuisines") or [])],
        "price": v.get("budget"), "closed": not v.get("is_active", True), "aspects": {},
        "extra": {"chain": (v.get("chain") or {}).get("name"), "image": v.get("hero_listing_image"),
                  "with_comment": v.get("review_with_comment_number")},
    }


def collect(city: dict, settings: dict, log=print, spacing: float = 2.0) -> tuple[list, float]:
    vendors: dict[str, dict] = {}
    for i, (lat, lon) in enumerate(city["delivery_points"]):
        offset = 0
        while True:
            r = http.get(URL, params=dict(latitude=lat, longitude=lon, language_id=1,
                                          include="characteristics", dynamic_pricing=0,
                                          configuration="Variant1", country="no",
                                          vertical="restaurants", limit=100, offset=offset,
                                          customer_type="regular"),
                         headers={"x-disco-client-id": "web"}, log=log)
            if not r.ok:
                log(f"  foodora point {i}: HTTP {r.status_code}")
                break
            data = r.json()["data"]
            for v in data.get("items", []):
                vendors[v["code"]] = parse_vendor(v)
            offset += 100
            if offset >= (data.get("available_count") or 0):
                break
            time.sleep(spacing)
        log(f"  foodora point {i}: {len(vendors)} unique")
        time.sleep(spacing)
    return list(vendors.values()), 0.0
