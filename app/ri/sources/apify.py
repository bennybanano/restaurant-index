"""Minimal Apify client: start an actor run with a hard cost cap, wait, read items."""
from __future__ import annotations

import time

import requests

API = "https://api.apify.com/v2"


def _h(token: str) -> dict:
    # In the Claude cloud sandbox the proxy injects the token; on Unraid we send it.
    return {"Authorization": f"Bearer {token}"} if token and token != "proxy-injected" else {}


def month_usage(token: str) -> float:
    return credit(token)["used"]


def credit(token: str) -> dict:
    """The account's own numbers for the current billing cycle (the free plan gives $5 a cycle,
    and a cycle starts on the day the account was made, not on the 1st)."""
    r = requests.get(f"{API}/users/me/limits", headers=_h(token), timeout=30)
    r.raise_for_status()
    d = r.json()["data"]
    used = float(d["current"].get("monthlyUsageUsd") or 0)
    limit = float(d["limits"].get("maxMonthlyUsageUsd") or 0)
    cyc = d.get("monthlyUsageCycle") or {}
    return {"used": used, "limit": limit, "left": max(0.0, limit - used),
            "cycle_start": cyc.get("startAt"), "cycle_end": cyc.get("endAt")}


def run_actor(actor: str, payload: dict, token: str, max_usd: float, log=print,
              poll: int = 15, timeout_s: int = 3600) -> tuple[list, float]:
    """Returns (items, cost_usd). max_usd is enforced by Apify itself."""
    max_usd = max(0.5, round(max_usd, 2))  # Apify refuses caps below $0.50
    r = requests.post(f"{API}/acts/{actor}/runs", params={"maxTotalChargeUsd": max_usd},
                      json=payload, headers=_h(token), timeout=60)
    r.raise_for_status()
    run = r.json()["data"]
    log(f"  apify {actor}: run {run['id']} started (cap ${max_usd})")
    t0 = time.time()
    while run["status"] in ("READY", "RUNNING"):
        if time.time() - t0 > timeout_s:
            raise TimeoutError(f"apify run {run['id']} still running after {timeout_s}s")
        time.sleep(poll)
        run = requests.get(f"{API}/actor-runs/{run['id']}", headers=_h(token), timeout=30).json()["data"]
    cost = float(run.get("usageTotalUsd") or 0)
    log(f"  apify {actor}: {run['status']} in {(time.time()-t0):.0f}s, ${cost:.3f}")
    items = fetch_dataset(run["defaultDatasetId"], token)
    return items, cost


def fetch_dataset(dataset_id: str, token: str) -> list:
    out, offset = [], 0
    while True:
        r = requests.get(f"{API}/datasets/{dataset_id}/items",
                         params={"clean": "true", "format": "json", "offset": offset, "limit": 1000},
                         headers=_h(token), timeout=60)
        r.raise_for_status()
        batch = r.json()
        out += batch
        if len(batch) < 1000:
            return out
        offset += 1000
