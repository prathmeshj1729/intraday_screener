"""Daily close history: background fetch into SQLite, in-memory lookups."""
from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.cache import CandleCache
from app.calc import period_change
from app.upstox_client import TokenError, UpstoxClient, UpstoxError

log = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")
LOOKBACK_DAYS = 400  # 52W plus a buffer for holidays and long weekends
OVERLAP_DAYS = 7     # on incremental updates, re-fetch a few recent days


def today_ist() -> date:
    return datetime.now(IST).date()


class History:
    def __init__(self, client: UpstoxClient, keys: list[str], cache: CandleCache | None = None):
        self._client = client
        self._keys = keys
        self._cache = cache or CandleCache()
        self._series: dict[str, tuple[list[date], list[float]]] = {}
        self._task: asyncio.Task | None = None
        self.built_on: date | None = None
        self.progress = {"done": 0, "total": 0, "running": False, "errors": 0, "error": None}
        for k, rows in self._cache.load_all().items():
            self._set(k, rows)

    def _set(self, key: str, rows: list[tuple[date, float]]) -> None:
        self._series[key] = ([d for d, _ in rows], [c for _, c in rows])

    # ---- building ----
    def ensure_fresh(self) -> None:
        """Start a background refresh if today's hasn't run (or isn't running)."""
        if self.built_on == today_ist() or (self._task and not self._task.done()):
            return
        self._task = asyncio.create_task(self._build())

    async def _build(self) -> None:
        today = today_ist()
        fetched = self._cache.fetched_on()
        todo = [k for k in self._keys if fetched.get(k) != today]
        self.progress = {"done": len(self._keys) - len(todo), "total": len(self._keys),
                         "running": bool(todo), "errors": 0, "error": None}
        if todo:
            log.info("History: fetching daily candles for %d instruments", len(todo))
        token_failed = False

        async def one(key: str) -> None:
            nonlocal token_failed
            if token_failed:
                return
            have = self._series.get(key)
            start = (have[0][-1] - timedelta(days=OVERLAP_DAYS)) if have and have[0] else \
                today - timedelta(days=LOOKBACK_DAYS)
            try:
                raw = await self._client.daily_candles(key, start.isoformat(), today.isoformat())
            except TokenError:
                token_failed = True
                self.progress["error"] = "token"
                return
            except UpstoxError as e:
                self.progress["errors"] += 1
                log.warning("History fetch failed for %s: %s", key, e)
                return
            rows = sorted((date.fromisoformat(r[0][:10]), float(r[4])) for r in raw)
            self._cache.save(key, rows, today)
            merged = dict(zip(*have)) if have else {}
            merged.update(rows)
            cutoff = today - timedelta(days=LOOKBACK_DAYS)
            self._set(key, sorted((d, c) for d, c in merged.items() if d >= cutoff))
            self.progress["done"] += 1

        await asyncio.gather(*(one(k) for k in todo))
        self.progress["running"] = False
        if not token_failed and not self.progress["errors"]:
            self.built_on = today
        log.info("History: done (%d/%d, %d errors)", self.progress["done"],
                 self.progress["total"], self.progress["errors"])

    # ---- lookups ----
    def change(self, key: str | None, current: float | None, tf: str) -> float | None:
        if not key or key not in self._series:
            return None
        days, closes = self._series[key]
        return period_change(current, days, closes, today_ist(), tf)

    def closes(self, key: str) -> tuple[list[date], list[float]] | None:
        return self._series.get(key)
