"""שכבת SQLite. כל חיפוש הוא רשומה עצמאית; ריצות, תוצאות והתראות מקושרות ל-search_id בלבד."""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

from .config import get_settings
from .models import Offer, RunSummary, Search, SearchIn

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS searches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    data TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_run_at TEXT,
    last_status TEXT,
    last_error TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    search_id INTEGER NOT NULL REFERENCES searches(id) ON DELETE CASCADE,
    trigger TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    error TEXT,
    summary TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_search ON runs(search_id, id DESC);
CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    search_id INTEGER NOT NULL REFERENCES searches(id) ON DELETE CASCADE,
    observed_at TEXT NOT NULL,
    price_per_person REAL NOT NULL,
    currency TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_hist_search ON price_history(search_id, observed_at);
CREATE TABLE IF NOT EXISTS alerts_sent (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    search_id INTEGER NOT NULL REFERENCES searches(id) ON DELETE CASCADE,
    signature TEXT NOT NULL,
    price_total REAL NOT NULL,
    sent_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_alerts_sig ON alerts_sent(search_id, signature);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


def now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


def _dt(s: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(s) if s else None


@contextmanager
def connect(path: Optional[Path] = None) -> Iterator[sqlite3.Connection]:
    path = path or get_settings().database_path
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        conn = sqlite3.connect(path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


def init_db() -> None:
    with connect() as c:
        c.executescript(SCHEMA)


# ---------- searches ----------

def _row_to_search(r: sqlite3.Row) -> Search:
    data = json.loads(r["data"])
    data.update(
        id=r["id"], active=bool(r["active"]),
        created_at=_dt(r["created_at"]), updated_at=_dt(r["updated_at"]),
        last_run_at=_dt(r["last_run_at"]), last_status=r["last_status"], last_error=r["last_error"],
    )
    return Search.model_validate(data)


def list_searches(active_only: bool = False) -> list[Search]:
    q = "SELECT * FROM searches" + (" WHERE active = 1" if active_only else "") + " ORDER BY id"
    with connect() as c:
        return [_row_to_search(r) for r in c.execute(q)]


def get_search(search_id: int) -> Optional[Search]:
    with connect() as c:
        r = c.execute("SELECT * FROM searches WHERE id = ?", (search_id,)).fetchone()
        return _row_to_search(r) if r else None


def create_search(s: SearchIn) -> Search:
    ts = _iso(now())
    data = s.model_dump(mode="json", exclude={"active"})
    with connect() as c:
        cur = c.execute(
            "INSERT INTO searches (data, active, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (json.dumps(data, ensure_ascii=False), int(s.active), ts, ts),
        )
        sid = cur.lastrowid
    return get_search(sid)  # type: ignore[return-value]


def update_search(search_id: int, s: SearchIn) -> Optional[Search]:
    data = s.model_dump(mode="json", exclude={"active"})
    with connect() as c:
        cur = c.execute(
            "UPDATE searches SET data = ?, active = ?, updated_at = ? WHERE id = ?",
            (json.dumps(data, ensure_ascii=False), int(s.active), _iso(now()), search_id),
        )
        if cur.rowcount == 0:
            return None
    return get_search(search_id)


def set_active(search_id: int, active: bool) -> Optional[Search]:
    with connect() as c:
        c.execute("UPDATE searches SET active = ?, updated_at = ? WHERE id = ?", (int(active), _iso(now()), search_id))
    return get_search(search_id)


def delete_search(search_id: int) -> bool:
    with connect() as c:
        return c.execute("DELETE FROM searches WHERE id = ?", (search_id,)).rowcount > 0


def mark_search_run(search_id: int, status: str, error: Optional[str]) -> None:
    with connect() as c:
        c.execute(
            "UPDATE searches SET last_run_at = ?, last_status = ?, last_error = ? WHERE id = ?",
            (_iso(now()), status, error, search_id),
        )


# ---------- runs ----------

def start_run(search_id: int, trigger: str) -> int:
    with connect() as c:
        cur = c.execute(
            "INSERT INTO runs (search_id, trigger, status, started_at) VALUES (?, ?, 'running', ?)",
            (search_id, trigger, _iso(now())),
        )
        return cur.lastrowid  # type: ignore[return-value]


def finish_run(summary: RunSummary) -> None:
    with connect() as c:
        c.execute(
            "UPDATE runs SET status = ?, finished_at = ?, error = ?, summary = ? WHERE id = ?",
            (summary.status, _iso(summary.finished_at), summary.error,
             summary.model_dump_json(), summary.run_id),
        )


def latest_run(search_id: int, with_offers_only: bool = True) -> Optional[RunSummary]:
    q = "SELECT summary FROM runs WHERE search_id = ? AND summary IS NOT NULL"
    if with_offers_only:
        q += " AND status IN ('ok', 'partial')"
    q += " ORDER BY id DESC LIMIT 1"
    with connect() as c:
        r = c.execute(q, (search_id,)).fetchone()
    return RunSummary.model_validate_json(r["summary"]) if r else None


def list_runs(search_id: int, limit: int = 20) -> list[dict]:
    with connect() as c:
        rows = c.execute(
            "SELECT id, trigger, status, started_at, finished_at, error, summary FROM runs "
            "WHERE search_id = ? ORDER BY id DESC LIMIT ?", (search_id, limit),
        ).fetchall()
    out = []
    for r in rows:
        best = deals = None
        emailed = False
        if r["summary"]:
            s = json.loads(r["summary"])
            offers = s.get("offers") or []
            best = min((o["price_total"] for o in offers), default=None)
            deals = s.get("deals_count")
            emailed = s.get("emailed", False)
        out.append(dict(id=r["id"], trigger=r["trigger"], status=r["status"], started_at=r["started_at"],
                        finished_at=r["finished_at"], error=r["error"], best_price=best,
                        deals_count=deals, emailed=emailed))
    return out


# ---------- history / alerts ----------

def add_price_history(search_id: int, prices_per_person: list[float], currency: str) -> None:
    ts = _iso(now())
    with connect() as c:
        c.executemany(
            "INSERT INTO price_history (search_id, observed_at, price_per_person, currency) VALUES (?, ?, ?, ?)",
            [(search_id, ts, p, currency) for p in prices_per_person],
        )


def price_history(search_id: int, days: int = 45) -> list[float]:
    with connect() as c:
        rows = c.execute(
            "SELECT price_per_person FROM price_history WHERE search_id = ? "
            "AND observed_at >= datetime('now', ?)", (search_id, f"-{days} days"),
        ).fetchall()
    return [r[0] for r in rows]


def last_alert(search_id: int, signature: str) -> Optional[float]:
    with connect() as c:
        r = c.execute(
            "SELECT MIN(price_total) FROM alerts_sent WHERE search_id = ? AND signature = ?",
            (search_id, signature),
        ).fetchone()
    return r[0] if r and r[0] is not None else None


def record_alerts(search_id: int, offers: list[Offer]) -> None:
    ts = _iso(now())
    with connect() as c:
        c.executemany(
            "INSERT INTO alerts_sent (search_id, signature, price_total, sent_at) VALUES (?, ?, ?, ?)",
            [(search_id, o.signature, o.price_total, ts) for o in offers],
        )


def get_meta(key: str) -> Optional[str]:
    with connect() as c:
        r = c.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return r[0] if r else None


def set_meta(key: str, value: str) -> None:
    with connect() as c:
        c.execute("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                  (key, value))


