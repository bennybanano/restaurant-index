"""SQLite storage: every collection run is kept, so history (trends) builds up over time."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from .config import DATA_DIR

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, city TEXT, source TEXT, started TEXT, finished TEXT,
  status TEXT, n INTEGER DEFAULT 0, cost_usd REAL DEFAULT 0, note TEXT);
CREATE TABLE IF NOT EXISTS obs (
  run_id INTEGER, source_id TEXT, data TEXT, PRIMARY KEY (run_id, source_id));
CREATE TABLE IF NOT EXISTS bundles (city TEXT PRIMARY KEY, built TEXT, json TEXT);
CREATE TABLE IF NOT EXISTS log (ts TEXT, msg TEXT);
"""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DATA_DIR / "ri.sqlite3", timeout=30)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def start_run(c, city, source) -> int:
    cur = c.execute("INSERT INTO runs (city, source, started, status) VALUES (?,?,?, 'running')",
                    (city, source, now()))
    c.commit()
    return cur.lastrowid


def finish_run(c, run_id, obs: list[dict], cost: float, status="ok", note="", when: str | None = None):
    c.executemany("INSERT OR REPLACE INTO obs (run_id, source_id, data) VALUES (?,?,?)",
                  [(run_id, o["source_id"], json.dumps(o, ensure_ascii=False)) for o in obs])
    c.execute("UPDATE runs SET finished=?, status=?, n=?, cost_usd=?, note=? WHERE id=?",
              (when or now(), status, len(obs), cost, note, run_id))
    c.commit()


def fail_run(c, run_id, note):
    c.execute("UPDATE runs SET finished=?, status='failed', note=? WHERE id=?", (now(), note[:500], run_id))
    c.commit()


def latest_runs(c, city) -> dict:
    rows = c.execute("""SELECT r.* FROM runs r JOIN (SELECT source, MAX(id) mid FROM runs
                        WHERE city=? AND status='ok' GROUP BY source) x ON r.id = x.mid""", (city,)).fetchall()
    return {r["source"]: dict(r) for r in rows}


def run_obs(c, run_id) -> list[dict]:
    return [json.loads(r["data"]) for r in c.execute("SELECT data FROM obs WHERE run_id=?", (run_id,))]


def history(c, city, source, min_days: int = 20) -> dict:
    """{source_id: (older_obs, run_finished)} from the newest run at least min_days older
    than the latest one; used to measure reviews added between snapshots."""
    runs = c.execute("SELECT id, finished FROM runs WHERE city=? AND source=? AND status='ok' ORDER BY id DESC",
                     (city, source)).fetchall()
    if len(runs) < 2:
        return {}
    latest = datetime.fromisoformat(runs[0]["finished"].replace("Z", "+00:00"))
    for r in runs[1:]:
        t = datetime.fromisoformat(r["finished"].replace("Z", "+00:00"))
        if (latest - t).days >= min_days:
            return {o["source_id"]: (o, r["finished"]) for o in run_obs(c, r["id"])}
    return {}


def month_cost(c) -> float:
    month = now()[:7]
    r = c.execute("SELECT COALESCE(SUM(cost_usd),0) s FROM runs WHERE substr(started,1,7)=?", (month,)).fetchone()
    return float(r["s"])


def save_bundle(c, city, bundle: dict):
    c.execute("INSERT OR REPLACE INTO bundles (city, built, json) VALUES (?,?,?)",
              (city, now(), json.dumps(bundle, ensure_ascii=False, separators=(",", ":"))))
    c.commit()


def get_bundle(c, city) -> str | None:
    r = c.execute("SELECT json FROM bundles WHERE city=?", (city,)).fetchone()
    return r["json"] if r else None


def add_log(c, msg):
    c.execute("INSERT INTO log (ts, msg) VALUES (?,?)", (now(), msg))
    c.execute("DELETE FROM log WHERE ts < datetime('now','-90 days')")
    c.commit()


def recent_log(c, n=200) -> list[dict]:
    return [dict(r) for r in c.execute("SELECT ts, msg FROM log ORDER BY rowid DESC LIMIT ?", (n,))]
