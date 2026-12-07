"""Polite HTTP helper: one session, backoff on 429/5xx, spacing between calls."""
from __future__ import annotations

import time

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

_session = requests.Session()
_session.headers.update({"User-Agent": UA, "Accept": "application/json",
                         "Accept-Language": "nb-NO,nb;q=0.9,en;q=0.8"})


def get(url: str, *, params=None, headers=None, tries: int = 6, timeout: int = 40,
        backoff: float = 20.0, log=print) -> requests.Response:
    last = None
    for attempt in range(tries):
        try:
            r = _session.get(url, params=params, headers=headers, timeout=timeout)
        except requests.RequestException as e:  # network hiccup
            last = e
            time.sleep(backoff)
            continue
        if r.status_code == 429 or r.status_code >= 500:
            ra = r.headers.get("Retry-After")
            wait = int(ra) if ra and ra.isdigit() else backoff * (1 + attempt * 0.5)
            log(f"  {r.status_code} from {url.split('/')[2]}, waiting {wait:.0f}s")
            time.sleep(wait)
            last = r
            continue
        return r
    if isinstance(last, requests.Response):
        return last
    raise RuntimeError(f"GET failed after {tries} tries: {url}: {last}")


def post_json(url: str, payload, *, params=None, headers=None, timeout: int = 60):
    return _session.post(url, json=payload, params=params, headers=headers, timeout=timeout)
