"""SQLite store for daily closes (data/cache.db)."""
from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from app.instruments import DATA

DB_PATH = DATA / "cache.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS candles (
    key   TEXT NOT NULL,
    day   TEXT NOT NULL,          -- ISO date, IST trading day
    close REAL NOT NULL,
    PRIMARY KEY (key, day)
);
CREATE TABLE IF NOT EXISTS fetch_log (
    key        TEXT PRIMARY KEY,
    fetched_on TEXT NOT NULL      -- ISO date (IST) of the last successful fetch
);
"""


class CandleCache:
    def __init__(self, path: Path = DB_PATH):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(_SCHEMA)

    def close(self) -> None:
        self.db.close()

    def save(self, key: str, rows: list[tuple[date, float]], fetched_on: date) -> None:
        with self.db:
            self.db.executemany(
                "INSERT OR REPLACE INTO candles (key, day, close) VALUES (?, ?, ?)",
                [(key, d.isoformat(), c) for d, c in rows],
            )
            self.db.execute(
                "INSERT OR REPLACE INTO fetch_log (key, fetched_on) VALUES (?, ?)",
                (key, fetched_on.isoformat()),
            )

    def fetched_on(self) -> dict[str, date]:
        return {k: date.fromisoformat(d) for k, d in self.db.execute("SELECT key, fetched_on FROM fetch_log")}

    def load_all(self) -> dict[str, list[tuple[date, float]]]:
        """Every key's closes, oldest first."""
        out: dict[str, list[tuple[date, float]]] = {}
        for k, d, c in self.db.execute("SELECT key, day, close FROM candles ORDER BY key, day"):
            out.setdefault(k, []).append((date.fromisoformat(d), c))
        return out
