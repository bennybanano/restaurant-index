"""FastAPI app: serves the single-page UI, the scored bundle and the admin actions."""
from __future__ import annotations

import json
import os
import threading

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__, db, pipeline
from .config import STATIC_DIR, load_cities, load_settings, save_settings
from .scheduler import Scheduler
from .sources import apify

app = FastAPI(title="Restaurant Index", version=__version__)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
_job = {"running": False, "what": None, "log": []}
_lock = threading.Lock()


def _log(msg: str):
    _job["log"].append(msg)
    _job["log"] = _job["log"][-300:]
    print(msg, flush=True)


def run_job(what: str, fn, *args):
    with _lock:
        if _job["running"]:
            return False
        _job.update(running=True, what=what, log=[])

    def target():
        try:
            fn(*args, log=_log)
        except Exception as e:  # surfaced in the status panel
            _log(f"failed: {e}")
        finally:
            _job["running"] = False
    threading.Thread(target=target, daemon=True).start()
    return True


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/cities")
def cities():
    c = db.connect()
    out = []
    for cid, city in load_cities().items():
        runs = db.latest_runs(c, cid)
        out.append({"id": cid, "name": city["name"], "sources": {k: r["finished"] for k, r in runs.items()}})
    return out


@app.get("/api/bundle/{city}")
def bundle(city: str):
    raw = db.get_bundle(db.connect(), city)
    if not raw:
        raise HTTPException(404, "No data yet for this city: run a refresh first.")
    return Response(raw, media_type="application/json", headers={"Cache-Control": "no-cache"})


@app.get("/api/status")
def status():
    c = db.connect()
    s = load_settings()
    token = s.get("apify_token") or ""
    runs = [dict(r) for r in c.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 40")]
    credit = None
    if token:
        try:
            credit = apify.credit(token)
        except Exception:
            pass
    return {"version": __version__, "job": _job, "month_cost_usd": round(db.month_cost(c), 3), "credit": credit,
            "settings": {**{k: v for k, v in s.items() if k != "apify_token"},
                         "apify_token_set": bool(token), "apify_token_hint": token[-4:] if token else ""},
            "runs": runs, "log": db.recent_log(c, 60)}


@app.post("/api/settings")
async def settings(req: Request):
    body = await req.json()
    if body.get("apify_token") == "":
        body.pop("apify_token")  # empty field = keep the stored token
    if body.get("clear_token"):
        body["apify_token"] = ""
    for k in ("apify_monthly_budget_usd",):
        if k in body:
            body[k] = max(0.0, min(5.0, float(body[k])))
    save_settings(body)
    return status()


@app.post("/api/refresh/{city}")
async def refresh(city: str, req: Request):
    if city not in load_cities():
        raise HTTPException(404, "unknown city")
    body = await req.json()
    sources = [s for s in body.get("sources", []) if s in ("google", "tripadvisor", "wolt", "foodora", "osm")]
    if not sources:
        raise HTTPException(400, "no sources")
    ok = run_job(f"refresh {city}: {', '.join(sources)}", pipeline.collect, city, sources)
    return JSONResponse({"started": ok, "job": _job}, status_code=202 if ok else 409)


@app.post("/api/rebuild/{city}")
def rebuild(city: str):
    ok = run_job(f"rebuild {city}", pipeline.rebuild, city)
    return {"started": ok}


def serve():
    for cid in load_cities():
        try:
            pipeline.import_seed(cid)
            if not db.get_bundle(db.connect(), cid) and db.latest_runs(db.connect(), cid):
                pipeline.rebuild(cid)
        except Exception as e:
            print(f"startup {cid}: {e}", flush=True)
    Scheduler(run_job).start()
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8080")), log_level="warning")
