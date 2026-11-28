"""Baza SQLite: oferty, historia cen, przebiegi, cache geokodowania."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .models import Offer

SCHEMA = """
CREATE TABLE IF NOT EXISTS offers (
    key TEXT PRIMARY KEY,
    source TEXT NOT NULL, source_id TEXT NOT NULL, url TEXT NOT NULL, kind TEXT NOT NULL,
    title TEXT, price REAL, area_m2 REAL, plot_m2 REAL, rooms INTEGER, year_built INTEGER,
    street TEXT, city TEXT, lat REAL, lon REAL, geo_precision TEXT,
    description TEXT, params TEXT DEFAULT '{}', tags TEXT DEFAULT '[]', metrics TEXT DEFAULT '{}',
    portal_created TEXT,
    first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, details_at TEXT, last_checked TEXT,
    status TEXT NOT NULL DEFAULT 'active', removed_at TEXT, missed_runs INTEGER DEFAULT 0,
    group_id TEXT
);
CREATE TABLE IF NOT EXISTS price_history (
    key TEXT NOT NULL, ts TEXT NOT NULL, price REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ph_key ON price_history(key);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, source TEXT, kind TEXT,
    found INTEGER, ok INTEGER, error TEXT
);
CREATE TABLE IF NOT EXISTS geocache (
    query TEXT PRIMARY KEY, lat REAL, lon REAL
);
"""

FIELDS = ("title", "price", "area_m2", "plot_m2", "rooms", "year_built", "street", "city",
          "lat", "lon", "geo_precision", "description", "portal_created")


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class DB:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def close(self):
        self.conn.commit()
        self.conn.close()

    # ---------- odczyt ----------
    def get(self, key: str) -> Optional[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM offers WHERE key=?", (key,)).fetchone()

    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM offers").fetchone()[0]

    def all(self, status: Optional[str] = None) -> list[sqlite3.Row]:
        if status:
            return self.conn.execute("SELECT * FROM offers WHERE status=? ORDER BY first_seen DESC", (status,)).fetchall()
        return self.conn.execute("SELECT * FROM offers ORDER BY first_seen DESC").fetchall()

    def history(self, key: str) -> list[tuple[str, float]]:
        return [(r["ts"], r["price"]) for r in
                self.conn.execute("SELECT ts, price FROM price_history WHERE key=? ORDER BY ts", (key,))]

    # ---------- zapis ----------
    def upsert(self, o: Offer, ts: str, with_details: bool) -> tuple[str, Optional[float]]:
        """Zwraca (zdarzenie, poprzednia_cena): 'new' | 'price' | 'back' | 'seen'."""
        row = self.get(o.key)
        params = json.dumps(o.params, ensure_ascii=False)
        if row is None:
            self.conn.execute(
                f"INSERT INTO offers (key, source, source_id, url, kind, {', '.join(FIELDS)}, params,"
                f" first_seen, last_seen, details_at) VALUES (?,?,?,?,?,{','.join('?' * len(FIELDS))},?,?,?,?)",
                (o.key, o.source, o.source_id, o.url, o.kind, *[getattr(o, f) for f in FIELDS], params,
                 ts, ts, ts if with_details else None))
            if o.price:
                self.conn.execute("INSERT INTO price_history VALUES (?,?,?)", (o.key, ts, o.price))
            return "new", None

        sets, vals = [], []
        for f in FIELDS:
            v = getattr(o, f)
            if v not in (None, ""):
                sets.append(f"{f}=?")
                vals.append(v)
        old_params = json.loads(row["params"] or "{}")
        sets += ["params=?", "last_seen=?", "missed_runs=0", "status='active'", "removed_at=NULL", "url=?"]
        vals += [json.dumps({**old_params, **o.params}, ensure_ascii=False), ts, o.url]
        if with_details:
            sets.append("details_at=?")
            vals.append(ts)
        self.conn.execute(f"UPDATE offers SET {', '.join(sets)} WHERE key=?", (*vals, o.key))

        event, old_price = "seen", row["price"]
        if o.price and old_price and abs(o.price - old_price) >= 1:
            self.conn.execute("INSERT INTO price_history VALUES (?,?,?)", (o.key, ts, o.price))
            event = "price"
        elif o.price and not old_price:
            self.conn.execute("INSERT INTO price_history VALUES (?,?,?)", (o.key, ts, o.price))
        if row["status"] != "active":
            event = "back"
        return event, old_price

    def mark_missed(self, key: str) -> int:
        self.conn.execute("UPDATE offers SET missed_runs = missed_runs + 1 WHERE key=?", (key,))
        return self.get(key)["missed_runs"]

    def mark_checked(self, key: str, ts: str, alive: bool):
        if alive:
            self.conn.execute("UPDATE offers SET last_checked=?, missed_runs=0 WHERE key=?", (ts, key))
        else:
            self.conn.execute("UPDATE offers SET last_checked=?, status='inactive', removed_at=? WHERE key=?",
                              (ts, ts, key))

    def set_derived(self, key: str, tags: list, metrics: dict, group_id: str):
        self.conn.execute("UPDATE offers SET tags=?, metrics=?, group_id=? WHERE key=?",
                          (json.dumps(tags, ensure_ascii=False), json.dumps(metrics), group_id, key))

    def set_geo(self, key: str, lat, lon, precision: str):
        self.conn.execute("UPDATE offers SET lat=?, lon=?, geo_precision=? WHERE key=?", (lat, lon, precision, key))

    def log_run(self, ts, source, kind, found, ok, error=None):
        self.conn.execute("INSERT INTO runs (ts, source, kind, found, ok, error) VALUES (?,?,?,?,?,?)",
                          (ts, source, kind, found, int(ok), error))

    def last_runs(self, limit=30):
        return self.conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()

    # ---------- geocache ----------
    def geo_cached(self, q: str):
        r = self.conn.execute("SELECT lat, lon FROM geocache WHERE query=?", (q,)).fetchone()
        return (r["lat"], r["lon"]) if r else None

    def geo_store(self, q: str, lat, lon):
        self.conn.execute("INSERT OR REPLACE INTO geocache VALUES (?,?,?)", (q, lat, lon))

    def commit(self):
        self.conn.commit()
