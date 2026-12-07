"""Entity resolution: link the same venue across sources.

Google is the base list (widest coverage). Other sources are attached one-to-one by a
score combining name similarity and distance; anything unmatched becomes its own venue
(e.g. delivery-only brands on Wolt). Manual overrides in data/<city>/overrides.json win.
"""
from __future__ import annotations

from rapidfuzz import fuzz

from .normalize import haversine_m, norm_name


def name_sim(a: str, b: str) -> float:
    na, nb = norm_name(a), norm_name(b)
    if not na or not nb:
        return 0.0
    full = max(fuzz.ratio(na, nb), fuzz.token_sort_ratio(na, nb))
    contain = max(fuzz.token_set_ratio(na, nb),
                  0.95 * fuzz.partial_ratio(na, nb) if min(len(na), len(nb)) >= 5 else 0)
    # Containment ("Egon" in "Egon Solsiden") is real evidence, but one shared word
    # ("Bakklandet" in "Sabrura Sticks & Sushi Bakklandet") must lose to a full-name match.
    ta, tb = set(na.split()), set(nb.split())
    cover = len(ta & tb) / max(len(ta), len(tb))
    return max(full, min(contain, 88 + 12 * cover))


def pair_score(a: dict, b: dict, loose_coords: bool = False) -> float:
    """0 = no match. Otherwise higher is better."""
    sim = name_sim(a["name"], b["name"])
    d = haversine_m(a.get("lat"), a.get("lon"), b.get("lat"), b.get("lon"))
    if d <= 60:
        need = 62
    elif d <= 200:
        need = 75
    elif d <= 600:
        need = 87
    elif loose_coords and d <= 4000:
        need = 95  # Tripadvisor sometimes puts unaddressed places at the town centre
    else:
        return 0.0
    if sim < need:
        return 0.0
    return sim - min(d, 4000) / 100.0


def attach(base: list[dict], others: list[dict], key: str, overrides: dict | None = None,
           loose_coords: bool = False) -> tuple[dict, list[dict]]:
    """Return ({base_index: other_obs}, unmatched_others)."""
    overrides = overrides or {}
    by_id = {o["source_id"]: o for o in others}
    assigned: dict[int, dict] = {}
    used: set[str] = set()
    base_idx = {b["id"]: i for i, b in enumerate(base)}
    for other_id, venue_id in overrides.items():
        if other_id in by_id and venue_id in base_idx:
            assigned[base_idx[venue_id]] = by_id[other_id]
            used.add(other_id)
        elif other_id in by_id and venue_id is None:
            used.add(other_id)  # explicitly "no match": keep as own venue
    cands = []
    for j, o in enumerate(others):
        if o["source_id"] in used:
            continue
        for i, b in enumerate(base):
            if i in assigned:
                continue
            s = pair_score(b, o, loose_coords)
            if s > 0:
                cands.append((s, i, j))
    cands.sort(reverse=True)
    for s, i, j in cands:
        o = others[j]
        if i in assigned or o["source_id"] in used:
            continue
        assigned[i] = dict(o, _match_score=round(s, 1))
        used.add(o["source_id"])
    unmatched = [o for o in others if o["source_id"] not in used]
    # Duplicate listings on one platform (old + new page for the same place): merge them.
    still = []
    for o in unmatched:
        best, best_i = 0.0, None
        for i, a in assigned.items():
            d = haversine_m(a.get("lat"), a.get("lon"), o.get("lat"), o.get("lon"))
            s = name_sim(a["name"], o["name"])
            if d <= 150 and s >= 90 and s > best:
                best, best_i = s, i
        if best_i is not None and overrides.get(o["source_id"], 1) is not None:
            assigned[best_i] = merge_obs(assigned[best_i], o)
        else:
            still.append(o)
    return assigned, still


def merge_obs(a: dict, b: dict) -> dict:
    """Pool two listings of the same venue on one platform (review-count weighted)."""
    na, nb = a.get("count") or 0, b.get("count") or 0
    out = dict(a)
    out["count"] = na + nb
    if a.get("rating") and b.get("rating") and na + nb:
        out["rating"] = round((a["rating"] * na + b["rating"] * nb) / (na + nb), 3)
    elif b.get("rating") and not a.get("rating"):
        out["rating"] = b["rating"]
    if a.get("hist") and b.get("hist"):
        out["hist"] = [x + y for x, y in zip(a["hist"], b["hist"])]
    elif b.get("hist") and not a.get("hist"):
        out["hist"] = None  # cannot pool a histogram with a listing that has none
    asp = {}
    for k in set(a.get("aspects") or {}) | set(b.get("aspects") or {}):
        xa, xb = (a.get("aspects") or {}).get(k), (b.get("aspects") or {}).get(k)
        asp[k] = round((xa * na + xb * nb) / (na + nb), 3) if xa and xb and na + nb else (xa or xb)
    out["aspects"] = asp
    out["merged"] = (a.get("merged") or []) + [{"id": b["source_id"], "name": b["name"], "url": b.get("url"),
                                               "count": nb, "rating": b.get("rating")}]
    return out
