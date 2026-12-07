"""Wolt public consumer API (free). Venue rating: score 0-10 plus volume (number of ratings).

Wolt lists venues that deliver to a coordinate, so we query a handful of points
spread over the city and merge. Wolt rate-limits hard: ~1 call per 20 s.
"""
from __future__ import annotations

import time

from .. import http

HOSTS = ["consumer-api.wolt.com", "restaurant-api.wolt.com"]


def parse_venue(v: dict, city_slug: str) -> dict:
    rt = v.get("rating") or {}
    loc = v.get("location") or [None, None]
    return {
        "source": "wolt", "source_id": v["id"], "name": v.get("name"),
        "lat": loc[1], "lon": loc[0], "address": v.get("address"),
        "rating": rt.get("score"), "scale": 10, "count": rt.get("volume") or 0,
        "hist": None, "url": f"https://wolt.com/nb/nor/{city_slug}/restaurant/{v.get('slug')}",
        "categories": v.get("tags") or [], "price": v.get("price_range"),
        "closed": False, "aspects": {},
        "extra": {"slug": v.get("slug"), "online": v.get("online"),
                  "short_description": v.get("short_description"),
                  "image": (v.get("image") or {}).get("url")},
    }


def collect(city: dict, settings: dict, log=print, spacing: float = 22.0) -> tuple[list, float]:
    venues: dict[str, dict] = {}
    for i, (lat, lon) in enumerate(city["delivery_points"]):
        r = None
        for attempt in range(8):
            host = HOSTS[attempt % 2]
            r = http.get(f"https://{host}/v1/pages/restaurants", params={"lat": lat, "lon": lon},
                         tries=1, log=log)
            if r.status_code != 429:
                break
            time.sleep(spacing)
        if r is None or not r.ok:
            log(f"  wolt point {i}: HTTP {getattr(r, 'status_code', '?')}, skipped")
            continue
        n = 0
        for s in r.json().get("sections", []):
            for it in s.get("items", []):
                v = it.get("venue")
                if v and v.get("product_line", "restaurant") == "restaurant":
                    venues[v["id"]] = parse_venue(v, city.get("wolt_city", city["id"]))
                    n += 1
        log(f"  wolt point {i}: {n} venues, {len(venues)} unique")
        time.sleep(spacing)
    return list(venues.values()), 0.0
