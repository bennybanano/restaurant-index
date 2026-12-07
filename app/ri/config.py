"""Settings. Everything lives under DATA_DIR so the Docker volume holds all state."""
from __future__ import annotations

import json
import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("RI_DATA_DIR", APP_DIR / "data_local"))
SEED_DIR = APP_DIR / "data" / "seed"
CITIES_FILE = APP_DIR / "data" / "cities.json"
GUIDES_DIR = APP_DIR / "data" / "guides"
STATIC_DIR = APP_DIR / "static"

DEFAULTS = {
    "apify_token": "",              # empty = Google/Tripadvisor refresh disabled
    "apify_monthly_budget_usd": 4.0,  # hard stop below Apify's free $5
    "free_refresh_weekday": 0,       # Wolt/Foodora/OSM weekly (0 = Monday)
    "refresh_hour": 4,
    "use_osm": False,                # Overpass refused this app (Dec 2026); set true to retry
}


def settings_path() -> Path:
    return DATA_DIR / "settings.json"


def load_settings() -> dict:
    s = dict(DEFAULTS)
    p = settings_path()
    if p.exists():
        try:
            s.update(json.loads(p.read_text()))
        except Exception:
            pass
    if os.environ.get("APIFY_TOKEN"):
        s["apify_token"] = os.environ["APIFY_TOKEN"]
    return s


def save_settings(new: dict) -> dict:
    s = load_settings()
    s.update({k: v for k, v in new.items() if k in DEFAULTS})
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    settings_path().write_text(json.dumps(s, indent=2))
    return s


def load_cities() -> dict:
    return json.loads(CITIES_FILE.read_text())
