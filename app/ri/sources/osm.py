"""OpenStreetMap via Overpass (free, ODbL). No ratings: used for venue list, cuisine,
opening hours and to catch places the platforms miss.

Note: overpass-api.de refuses Claude's cloud sandbox; it works from a home server.
"""
from __future__ import annotations

from .. import http

URL = "https://overpass-api.de/api/interpreter"
AMENITIES = "restaurant|cafe|bar|pub|fast_food|ice_cream|food_court|biergarten"


def collect(city: dict, settings: dict, log=print) -> tuple[list, float]:
    s, w, n, e = city["bbox"]
    q = (f'[out:json][timeout:90];nwr["amenity"~"^({AMENITIES})$"]({s},{w},{n},{e});out center tags;')
    r = http.get(URL, params={"data": q}, timeout=120, log=log)
    r.raise_for_status()
    out = []
    for el in r.json().get("elements", []):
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
