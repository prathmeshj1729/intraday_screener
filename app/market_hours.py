"""Is NSE open right now, and when did the last session close?

Uses Upstox's market timings API (/v2/market/timings/{date}), which already
accounts for NSE holidays and special sessions (e.g. a Sunday budget day).
If that call fails, falls back to Mon-Fri 09:15-15:30 IST without holidays.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.upstox_client import TokenError, UpstoxClient, UpstoxError

log = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")
OPEN, CLOSE = time(9, 15), time(15, 30)
EXCHANGE = "NSE"
LOOKBACK_DAYS = 12  # longest plausible run of non-trading days

Session = tuple[datetime, datetime] | None  # (start, end) in IST, or None = closed all day


def fallback_session(d: date) -> Session:
    """Regular hours on weekdays; no holiday knowledge."""
    if d.weekday() >= 5:
        return None
    return datetime.combine(d, OPEN, IST), datetime.combine(d, CLOSE, IST)


def is_open(now: datetime, session: Session) -> bool:
    return session is not None and session[0] <= now <= session[1]


def last_close(now: datetime, session_for) -> datetime | None:
    """End of the most recent session that finished at or before `now`."""
    for back in range(LOOKBACK_DAYS + 1):
        s = session_for(now.date() - timedelta(days=back))
        if s is not None and s[1] <= now:
            return s[1]
    return None


class MarketClock:
    def __init__(self, client: UpstoxClient):
        self._client = client
        self._sessions: dict[date, Session] = {}
        self._fallback_days: set[date] = set()

    async def session(self, d: date) -> Session:
        if d in self._sessions:
            return self._sessions[d]
        try:
            res = await self._client._get(f"/v2/market/timings/{d.isoformat()}")
            rows = [r for r in res.get("data") or [] if r.get("exchange") == EXCHANGE]
            s: Session = None
            if rows:
                s = (datetime.fromtimestamp(rows[0]["start_time"] / 1000, IST),
                     datetime.fromtimestamp(rows[0]["end_time"] / 1000, IST))
            self._sessions[d] = s
            return s
        except TokenError:
            raise
        except (UpstoxError, KeyError, ValueError) as e:
            if d not in self._fallback_days:
                log.warning("Market timings unavailable for %s (%s); assuming regular hours", d, e)
                self._fallback_days.add(d)
            return fallback_session(d)  # not cached: retried on the next call

    async def status(self, now: datetime | None = None) -> dict:
        now = now or datetime.now(IST)
        today = await self.session(now.date())
        # Prefetch earlier days so last_close() can run synchronously.
        days = [now.date() - timedelta(days=b) for b in range(LOOKBACK_DAYS + 1)]
        known: dict[date, Session] = {now.date(): today}
        for d in days[1:]:
            known[d] = await self.session(d)
            if known[d] is not None:  # found the previous session; stop early
                break
        open_now = is_open(now, today)
        as_of = now if open_now else last_close(now, lambda d: known.get(d))
        return {
            "market_open": open_now,
            "data_as_of": as_of.isoformat() if as_of else None,
            "session_today": [today[0].isoformat(), today[1].isoformat()] if today else None,
        }
