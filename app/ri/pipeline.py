"""collect -> snapshot -> match -> fit -> bundle (the JSON the web page ranks from)."""
from __future__ import annotations

import json
import statistics as st
import traceback
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import db, match, model
from .config import DATA_DIR, GUIDES_DIR, SEED_DIR, load_cities, load_settings
from .normalize import cuisines, is_food_place, norm_name, venue_type
from .sources import COLLECTORS, PAID, apify, google

SOURCE_ORDER = ["tripadvisor", "wolt", "foodora", "osm"]
LABELS = {"google": "Google", "tripadvisor": "Tripadvisor", "wolt": "Wolt", "foodora": "foodora",
          "osm": "OpenStreetMap", "ta_food": "Tripadvisor food", "ta_service": "Tripadvisor service",
          "ta_value": "Tripadvisor value", "ta_atmosphere": "Tripadvisor atmosphere"}


# ---------------------------------------------------------------- collection
REDISCOVER_DAYS = 85   # full Google search about once a quarter, id refresh in between


def _google_plan(c, city_id: str) -> tuple[list | None, str]:
    """Return (place ids to refresh, note). None means run a full discovery search."""
    rows = c.execute("SELECT id, finished, note FROM runs WHERE city=? AND source='google' AND status='ok' "
                     "ORDER BY finished DESC", (city_id,)).fetchall()
    if not rows:
        return None, "discover"
    last_disc = next((r for r in rows if not (r["note"] or "").startswith("refresh")), None)
    ids = [o["source_id"] for o in db.run_obs(c, rows[0]["id"])
           if is_food_place(o["categories"], o.get("name") or "") and not o.get("closed")]
    if last_disc is None or _age_days(last_disc["finished"]) >= REDISCOVER_DAYS:
        return ids, "discover"   # ids kept so collect() can fall back to a refresh
    return ids, "refresh"


def _age_days(ts: str) -> float:
    t = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - t).total_seconds() / 86400


def collect(city_id: str, sources: list[str], log=print, force: bool = False,
            budgets: dict | None = None) -> dict:
    """budgets: optional {source: max USD} that overrides the automatic split."""
    city = load_cities()[city_id]
    settings = load_settings()
    c = db.connect()
    results = {}
    for src in sources:
        kw, note = {}, ""
        if src == "osm" and not settings.get("use_osm"):
            continue  # off by default: Overpass refused this app, and it adds no ratings
        if src in PAID:
            if not settings.get("apify_token"):
                log(f"{src}: skipped, no Apify token in settings")
                continue
            spent = db.month_cost(c)
            left = settings["apify_monthly_budget_usd"] - spent
            try:  # the account's real balance wins (it also counts runs made outside this app)
                left = min(left, apify.credit(settings["apify_token"])["left"] - 0.05)
            except Exception as e:
                log(f"{src}: could not read Apify balance ({e}); using this app's own count")
            if src == "google":
                ids, note = _google_plan(c, city_id)
                if ids and note == "discover" and left < 2.5 and not (budgets or {}).get(src):
                    note = "refresh (full search postponed: not enough credit left this month)"
                if ids and note.startswith("refresh"):
                    kw["place_ids"] = ids
                need = len(ids) * google.PRICE_PER_PLACE * 1.1 + 0.05 if kw.get("place_ids") else 2.5
            else:
                need = 1.5
            if (budgets or {}).get(src):
                need = budgets[src]
            elif left < 0.5 and not force:
                log(f"{src}: skipped, monthly Apify budget used (${spent:.2f})")
                continue
            kw["budget_usd"] = need if (budgets or {}).get(src) else min(need, max(0.5, left))
        run_id = db.start_run(c, city_id, src)
        log(f"{src}: collecting for {city['name']}" + (f" ({note})" if note else ""))
        try:
            obs, cost = COLLECTORS[src](city, settings, log=log, **kw)
            db.finish_run(c, run_id, obs, cost, note=note)
            db.add_log(c, f"{city_id}/{src}: {len(obs)} venues, ${cost:.2f}")
            results[src] = len(obs)
        except Exception as e:  # keep going with the other sources
            db.fail_run(c, run_id, f"{type(e).__name__}: {e}")
            db.add_log(c, f"{city_id}/{src}: FAILED {e}")
            # expected refusals (RuntimeError from a collector) get one line, not a traceback
            log(f"{src}: failed: {e}" if isinstance(e, RuntimeError) else traceback.format_exc())
    rebuild(city_id, log=log)
    return results


def import_seed(city_id: str, log=print) -> bool:
    """First start: load the committed snapshot so the app works before any refresh."""
    c = db.connect()
    if db.latest_runs(c, city_id):
        return False
    folder = SEED_DIR / city_id
    if not folder.exists():
        return False
    for f in sorted(folder.glob("*.json")):
        payload = json.loads(f.read_text())
        run_id = db.start_run(c, city_id, payload["source"])
        db.finish_run(c, run_id, payload["obs"], payload.get("cost_usd", 0), note="seed",
                      when=payload.get("collected"))
        log(f"seed: {payload['source']} {len(payload['obs'])} venues ({payload.get('collected')})")
    rebuild(city_id, log=log)
    return True


def export_seed(city_id: str, log=print):
    c = db.connect()
    out = SEED_DIR / city_id
    out.mkdir(parents=True, exist_ok=True)
    for src, run in db.latest_runs(c, city_id).items():
        obs = db.run_obs(c, run["id"])
        (out / f"{src}.json").write_text(json.dumps(
            {"source": src, "collected": run["finished"], "cost_usd": run["cost_usd"], "obs": obs},
            ensure_ascii=False, indent=0))
        log(f"seed export: {src} {len(obs)}")


# ---------------------------------------------------------------- venues
def _in_bbox(o, bbox):
    s, w, n, e = bbox
    return o.get("lat") is not None and s <= o["lat"] <= n and w <= o["lon"] <= e


def load_overrides(city_id) -> dict:
    p = DATA_DIR / city_id / "overrides.json"
    seed = SEED_DIR / city_id / "overrides.json"
    for f in (p, seed):
        if f.exists():
            return json.loads(f.read_text())
    return {}


def load_guides(city_id) -> list[dict]:
    f = GUIDES_DIR / f"{city_id}.json"
    return json.loads(f.read_text())["entries"] if f.exists() else []


def build_venues(city: dict, latest: dict[str, list[dict]]) -> list[dict]:
    overrides = load_overrides(city["id"])
    google = [o for o in latest.get("google", []) if _in_bbox(o, city["bbox"]) and is_food_place(o["categories"], o.get("name") or "")]
    venues = [{"id": "g:" + o["source_id"], "name": o["name"], "lat": o["lat"], "lon": o["lon"],
               "address": o["address"], "obs": {"google": o}} for o in google]
    for src in SOURCE_ORDER:
        others = [o for o in latest.get(src, []) if _in_bbox(o, city["bbox"])]
        if not others:
            continue
        assigned, unmatched = match.attach(venues, others, src, overrides.get(src),
                                           loose_coords=(src == "tripadvisor"))
        for i, o in assigned.items():
            venues[i]["obs"][src] = o
        if src == "osm":
            continue  # OSM-only places have no ratings; not listed as venues
        for o in unmatched:
            venues.append({"id": src[0] + ":" + o["source_id"], "name": o["name"], "lat": o["lat"],
                           "lon": o["lon"], "address": o["address"], "obs": {src: o}})
    guides = load_guides(city["id"])
    for v in venues:
        cats = []
        for src in ["google", "tripadvisor", "wolt", "foodora", "osm"]:
            if src in v["obs"]:
                cats += v["obs"][src].get("categories") or []
        g = v["obs"].get("google")
        fo = v["obs"].get("foodora")
        if g and fo and fo.get("rating") and (fo.get("count") or 0) >= 5 and fo["count"] == g.get("count"):
            # foodora shows the Google rating for some restaurants (identical count, 8 of 86
            # matched places in Trondheim). The same reviews must not be counted twice.
            v["obs"]["foodora"] = {**fo, "rating": None, "copied_from": "google"}
        v["type"] = venue_type(g["categories"] if g else cats)
        v["cuisines"] = cuisines(cats)
        prices = [v["obs"][s]["price"] for s in ("google", "tripadvisor", "wolt", "foodora")
                  if s in v["obs"] and v["obs"][s].get("price")]
        v["price"] = round(st.median(prices), 1) if prices else None
        v["closed"] = bool((g and g.get("closed")) or
                           (not g and any(o.get("closed") for o in v["obs"].values())))
        v["delivery"] = [s for s in ("wolt", "foodora") if s in v["obs"]]
        v["image"] = next((v["obs"][s]["extra"].get("image") for s in ("google", "tripadvisor", "wolt")
                           if s in v["obs"] and v["obs"][s].get("extra", {}).get("image")), None)
        v["category"] = (g["categories"][0] if g and g["categories"] else (cats[0] if cats else ""))
        v["guides"] = [gd for gd in guides if match.name_sim(gd["name"], v["name"]) >= 90
                       or norm_name(gd["name"]) == norm_name(v["name"])]
    return venues


# ---------------------------------------------------------------- trends
def add_trends(c, city_id: str, venues: list[dict]):
    """Reviews added between two snapshots >= 20 days apart -> 'recent' signal per platform."""
    for src in ("google", "tripadvisor", "wolt", "foodora"):
        old = db.history(c, city_id, src)
        if not old:
            continue
        for v in venues:
            o = v["obs"].get(src)
            if not o or o["source_id"] not in old:
                continue
            prev, when = old[o["source_id"]]
            dn = (o.get("count") or 0) - (prev.get("count") or 0)
            if dn < 3:
                continue
            if o.get("hist") and prev.get("hist"):
                diff = [max(0, a - b) for a, b in zip(o["hist"], prev["hist"])]
                hs = model.hist_stats(diff)
                if hs:
                    o["recent"] = {"since": when, "n": hs[0], "rating": round(hs[1], 3), "hist": diff}
            elif o.get("rating") and prev.get("rating"):
                r_new = (o["count"] * o["rating"] - prev["count"] * prev["rating"]) / dn
                lo, hi = (0, 10) if o.get("scale") == 10 else (1, 5)
                o["recent"] = {"since": when, "n": dn, "rating": round(min(hi, max(lo, r_new)), 3)}


# ---------------------------------------------------------------- analysis
def platform_stats(venues: list[dict], fitted: dict) -> dict:
    out = {}
    for p in model.OVERALL:
        rows = [v["obs"][p] for v in venues if p in v["obs"] and v["obs"][p].get("rating")
                and v["obs"][p].get("count")]
        if not rows:
            continue
        r10 = [o["rating"] for o in rows if o["count"] >= 10]
        counts = [o["count"] for o in rows]
        hist = [0] * 5
        for o in rows:
            if o.get("hist"):
                hist = [a + b for a, b in zip(hist, o["hist"])]
        top = 9.0 if p == "wolt" else 4.5
        q = np.percentile(r10, [10, 25, 50, 75, 90]).round(2).tolist() if r10 else []
        prm = fitted["params"].get(p, {})
        out[p] = {
            "label": LABELS[p], "scale": 10 if p == "wolt" else 5, "venues": len(rows),
            "reviews": int(sum(counts)), "median_reviews": int(st.median(counts)),
            "mean_rating": round(float(np.mean(r10)), 3) if r10 else None,
            "sd_rating": round(float(np.std(r10)), 3) if r10 else None,
            "quantiles": q, "share_top": round(sum(1 for r in r10 if r >= top) / len(r10), 3) if r10 else None,
            "top_threshold": top, "star_hist": hist if sum(hist) else None,
            "within_sd": round(prm.get("s2", 0) ** 0.5, 3) if prm.get("s2") else None,
            "calib_a": prm.get("a"), "calib_b": prm.get("b"),
            "delta": round(prm.get("delta2", 0) ** 0.5, 4) if prm else None,
            "n_saturation": prm.get("n_saturation"),
            "ratings_10plus": [round(r, 2) for r in r10],
        }
    # pairwise agreement on venues both platforms rate (10+ reviews each)
    pairs = {}
    for i, p in enumerate(model.OVERALL):
        for q2 in model.OVERALL[i + 1:]:
            xs = [(v["obs"][p]["rating"], v["obs"][q2]["rating"]) for v in venues
                  if p in v["obs"] and q2 in v["obs"] and (v["obs"][p].get("count") or 0) >= 10
                  and (v["obs"][q2].get("count") or 0) >= 10 and v["obs"][p].get("rating") and v["obs"][q2].get("rating")]
            if len(xs) >= 8:
                a, b = np.array(xs).T
                pairs[f"{p}|{q2}"] = {"n": len(xs), "r": round(float(np.corrcoef(a, b)[0, 1]), 3)}
    return {"platforms": out, "pairs": pairs}


def flags_for(v: dict, sig: dict, robust: dict) -> list[str]:
    f = []
    total = sum((o.get("count") or 0) for k, o in v["obs"].items() if k != "osm")
    if total < 20:
        f.append("few_reviews")
    core = [p for p in model.OVERALL if p in sig]
    if core and all(p in ("wolt", "foodora") for p in core):
        f.append("delivery_only")
    if "google" not in v["obs"]:
        f.append("not_on_google")
    if (v["obs"].get("foodora") or {}).get("copied_from") == "google":
        f.append("foodora_copies_google")
    for k, z in robust.items():
        if k.startswith("_perfect_"):
            f.append("too_perfect:" + k[9:])
        if k.startswith("_z_"):
            f.append(("high_vs_others:" if z > 0 else "low_vs_others:") + k[3:])
    if v.get("closed"):
        f.append("closed")
    return f


# ---------------------------------------------------------------- bundle
def rebuild(city_id: str, log=print) -> dict:
    c = db.connect()
    city = load_cities()[city_id]
    runs = db.latest_runs(c, city_id)
    latest = {src: db.run_obs(c, r["id"]) for src, r in runs.items()}
    venues = build_venues(city, latest)
    add_trends(c, city_id, venues)
    live = [v for v in venues if not v["closed"]]
    fitted = model.fit(live, log=log)
    by_id = {v["id"]: i for i, v in enumerate(live)}
    out_venues = []
    for v in venues:
        i = by_id.get(v["id"])
        sig = fitted["signals"][i] if i is not None else model.build_signals(v, fitted["pools"])
        robust = {k: x for k, x in (fitted["robust"][i] if i is not None else {}).items()}
        mean, sd, contrib = model.posterior(sig, fitted["params"], model.lens_mult({"overall": 1}, {}),
                                            robust={k: x for k, x in robust.items() if not k.startswith("_")})
        obs = {}
        for src, o in v["obs"].items():
            if src == "osm":
                obs[src] = {"url": o["url"], "hours": o["extra"].get("opening_hours")}
                continue
            obs[src] = {k: o.get(k) for k in ("rating", "count", "hist", "url", "aspects", "recent")
                        if o.get(k) not in (None, {}, [])}
            if src == "tripadvisor" and o["extra"].get("ranking"):
                obs[src]["ranking"] = o["extra"]["ranking"]
        hist_sd = []
        for p in ("google", "tripadvisor"):
            o = v["obs"].get(p)
            hs = model.hist_stats(o["hist"]) if o and o.get("hist") else None
            if hs and hs[0] >= 10:
                hist_sd.append((hs[0], hs[2]))
        within_sd = (sum(n * var for n, var in hist_sd) / sum(n for n, _ in hist_sd)) ** 0.5 if hist_sd else None
        out_venues.append({
            "id": v["id"], "name": v["name"], "lat": v["lat"], "lon": v["lon"], "address": v["address"],
            "type": v["type"], "category": v["category"], "cuisines": v["cuisines"], "price": v["price"],
            "closed": v["closed"], "delivery": v["delivery"], "image": v["image"], "guides": v["guides"],
            "obs": obs,
            "sig": {p: [round(y, 4), round(e, 6), round(n, 1)] for p, (y, e, n) in sig.items()},
            "robust": robust,
            "theta": round(mean, 4), "sd": round(sd, 4), "score": round(model.to_score(mean), 1),
            "shares": {p: round(x["share"], 3) for p, x in contrib.items()},
            "within_sd": round(within_sd, 3) if within_sd else None,
            "reviews": int(sum((o.get("count") or 0) for k, o in v["obs"].items() if k != "osm")),
            "flags": flags_for(v, sig, robust),
        })
    sources = {src: {"label": LABELS.get(src, src), "collected": r["finished"], "venues": r["n"],
                     "cost_usd": r["cost_usd"], "seed": r["note"] == "seed"} for src, r in runs.items()}
    bundle = {"city": city, "generated": db.now(), "sources": sources,
              "params": fitted["params"], "lens_weights": model.LENS_WEIGHTS,
              "labels": LABELS, "stats": platform_stats(live, fitted), "venues": out_venues}
    db.save_bundle(c, city_id, bundle)
    log(f"bundle: {len(out_venues)} venues ({len(live)} open) for {city['name']}")
    return bundle
