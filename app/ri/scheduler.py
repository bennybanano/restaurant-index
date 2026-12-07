"""In-process scheduler: weekly free refresh (Wolt, foodora, OSM), monthly paid refresh
(Google, Tripadvisor through Apify) within the monthly budget. Checks once an hour."""
from __future__ import annotations

import threading
import time
from datetime import datetime

from . import db, pipeline
from .sources import apify
from .config import load_cities, load_settings


def credit_left(s) -> float:
    try:
        return apify.credit(s["apify_token"])["left"]
    except Exception:
        return 0.0


def run_all(jobs, log=print):
    """All cities in one background job, one after another (the job runner allows one at a time)."""
    for city, sources in jobs:
        pipeline.collect(city, sources, log=log)


class Scheduler(threading.Thread):
    def __init__(self, run_job):
        super().__init__(daemon=True)
        self.run_job = run_job

    def due(self, city, sources, days):
        runs = db.latest_runs(db.connect(), city)
        times = [runs[s]["finished"] for s in sources if s in runs]
        if len(times) < len(sources):
            return True
        last = min(datetime.fromisoformat(t.replace("Z", "+00:00")) for t in times)
        return (datetime.now(last.tzinfo) - last).days >= days

    def tick(self):
        s = load_settings()
        now = datetime.now()
        if now.hour != int(s.get("refresh_hour", 4)):
            return
        jobs = []
        for city in load_cities():
            # paid refresh once 25+ days old and the Apify cycle has credit again; checked daily,
            # so it lands just after the free credit renews and catches up after downtime
            if s.get("apify_token") and self.due(city, ["google", "tripadvisor"], 25) and credit_left(s) >= 1.5:
                jobs.append((city, ["wolt", "foodora", "osm", "google", "tripadvisor"]))
            elif now.weekday() == int(s.get("free_refresh_weekday", 0)) and self.due(city, ["wolt", "foodora"], 6):
                jobs.append((city, ["wolt", "foodora", "osm"]))
        if jobs:
            self.run_job("scheduled refresh: " + ", ".join(c for c, _ in jobs), run_all, jobs)

    def run(self):
        while True:
            try:
                self.tick()
            except Exception as e:
                print(f"scheduler: {e}", flush=True)
            time.sleep(3600)
