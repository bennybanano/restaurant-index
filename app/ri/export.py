"""Write a static copy of the site (no server needed): index.html + static/ + one bundle per city.

Used for the hosted preview; the page falls back to static/bundle-<city>.json when /api is absent.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import db
from .config import STATIC_DIR, load_cities


def export_static(out: str, log=print) -> Path:
    dst = Path(out)
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(STATIC_DIR, dst / "static", ignore=shutil.ignore_patterns("index.html", "bundle-*.json", "cities.json"))
    shutil.copy(STATIC_DIR / "index.html", dst / "index.html")
    c = db.connect()
    cities = []
    for cid, city in load_cities().items():
        raw = db.get_bundle(c, cid)
        if not raw:
            continue
        (dst / "static" / f"bundle-{cid}.json").write_text(raw)
        cities.append({"id": cid, "name": city["name"]})
        log(f"static export: {cid}")
    (dst / "static" / "cities.json").write_text(json.dumps(cities, ensure_ascii=False))
    return dst
