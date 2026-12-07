"""OpenStreetMap via Overpass (free, ODbL). No ratings: used for venue list, cuisine,
opening hours and to catch places the platforms miss.

Note: overpass-api.de refuses Claude's cloud sandbox; it works from a home server.
"""
from __future__ import annotations

import time

import requests

# Overpass asks clients to identify themselves; a borrowed browser identity got HTTP 406.
ENDPOINTS = ["https://overpass-api.de/api/interpreter",
             "https://overpass.kumi.systems/api/interpreter"]
HEADERS = {"User-Agent": "RestaurantIndex/0.1 (self-hosted personal restaurant guide)",
           "Accept": "application/json, */*;q=0.5"}
AMENITIES = "restaurant|cafe|bar|pub|fast_food|ice_cream|food_court|biergarten"


def _query(q: str, log=print) -> dict:
    errors = []
    for url in ENDPOINTS:
        host = url.split("/")[2]
        for attempt in range(3):
            try:
                r = requests.post(url, data={"data": q}, headers=HEADERS, timeout=180)
            except requests.RequestException as e:
                errors.append(f"{host}: {type(e).__name__}")
                break
            if r.status_code in (429, 503, 504):     # busy: Overpass asks clients to wait
                log(f"  osm: {host} busy (HTTP {r.status_code}), waiting")
                time.sleep(30 * (attempt + 1))
                continue
            if r.ok:
                try:
                    return r.json()
                except ValueError:  # an error or busy page sent with status 200
                    ctype = r.headers.get("Content-Type", "?")
                    errors.append(f"{host}: HTTP 200 but not JSON ({ctype}): {r.text[:120]!r}")
                    break
            errors.append(f"{host}: HTTP {r.status_code}")
            break
    raise RuntimeError("OpenStreetMap (Overpass) refused the query: " + "; ".join(errors))


def collect(city: dict, settings: dict, log=print) -> tuple[list, float]:
    s, w, n, e = city["bbox"]
    q = (f'[out:json][timeout:90];nwr["amenity"~"^({AMENITIES})$"]({s},{w},{n},{e});out center tags;')
    data = _query(q, log)
    out = []
    for el in data.get("elements", []):
        t = el.get("tags", {})
        if not t.get("name"):
            continue
        lat = el.get("lat") or (el.get("center") or {}).get("lat")
        lon = el.get("lon") or (el.get("center") or {}).get("lon")
        out.append({
            "source": "osm", "source_id": f"{el['type']}/{el['id']}", "name": t["name"],
            "lat": lat, "lon": lon,
            "address": " ".join(filter(None, [t.get("addr:street"), t.get("addr:housenumber")])) or None,
            "rating": None, "scale": 5, "count": 0, "hist": None,
            "url": f"https://www.openstreetmap.org/{el['type']}/{el['id']}",
            "categories": [t.get("amenity")] + [c.strip() for c in t.get("cuisine", "").split(";") if c.strip()],
            "price": None, "closed": False, "aspects": {},
            "extra": {"opening_hours": t.get("opening_hours"), "website": t.get("website")},
        })
    log(f"  osm: {len(out)} named venues")
    return out, 0.0
