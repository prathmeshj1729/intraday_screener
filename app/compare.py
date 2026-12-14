"""Normalised price series (start = 100) for the comparison chart."""
from __future__ import annotations

import asyncio
import time
from datetime import date, datetime, timedelta

from app.calc import TF_DAYS, reference_close
from app.history import IST, History
from app.upstox_client import UpstoxClient, UpstoxError

INTRADAY_TTL_S = 60


def normalise(values: list[float | None], base: float) -> list[float | None]:
    return [None if v is None else round(v / base * 100, 3) for v in values]


def daily_series(history: History, key: str, ltp: float | None, as_of: date, today: date, tf: str
                 ) -> tuple[float, dict[date, float]] | None:
    """Closes from the reference date to `as_of`, with the live/last price as the
    final point (Upstox's daily candles can lag a day or two behind).

    The reference date is today - N days, exactly as for the bar chart, so the
    line's last value equals the bar's % change."""
    s = history.closes(key)
    if not s:
        return None
    days, closes = s
    ref = reference_close(days, closes, today - timedelta(days=TF_DAYS[tf]))
    if ref is None:
        return None
    ref_day, ref_close = ref
    points = {d: c for d, c in zip(days, closes) if ref_day <= d <= as_of}
    if ltp is not None:
        points[as_of] = ltp
    return ref_close, points


class IntradayCache:
    """5-minute candles for one session, per key, cached for a minute."""

    def __init__(self, client: UpstoxClient):
        self._client = client
        self._cache: dict[tuple[str, date, bool], tuple[float, list[tuple[datetime, float]]]] = {}

    async def get(self, key: str, session_day: date, live: bool) -> list[tuple[datetime, float]]:
        ck = (key, session_day, live)
        hit = self._cache.get(ck)
        if hit and (not live and hit[1] or time.monotonic() - hit[0] < INTRADAY_TTL_S):
            return hit[1]
        if live:
            path = f"/v3/historical-candle/intraday/{key}/minutes/5"
        else:
            d = session_day.isoformat()
            path = f"/v3/historical-candle/{key}/minutes/5/{d}/{d}"
        res = await self._client._get(path)
        rows = sorted((datetime.fromisoformat(r[0]), float(r[4])) for r in (res.get("data") or {}).get("candles") or [])
        self._cache[ck] = (time.monotonic(), rows)
        return rows

    async def many(self, keys: list[str], session_day: date, live: bool) -> dict[str, list]:
        async def one(k):
            try:
                return k, await self.get(k, session_day, live)
            except UpstoxError:
                return k, []
        return dict(await asyncio.gather(*(one(k) for k in keys)))


def merge(series: dict[str, dict], fmt) -> tuple[list[str], dict[str, list[float | None]]]:
    """Align {slug: {x: value}} on the union of x values (sorted)."""
    xs = sorted({x for pts in series.values() for x in pts})
    return [fmt(x) for x in xs], {slug: [pts.get(x) for x in xs] for slug, pts in series.items()}


def fmt_day(d: date) -> str:
    return d.isoformat()


def fmt_time(t: datetime) -> str:
    return t.astimezone(IST).strftime("%H:%M")
