"""Percentage-change calculations (pure functions, unit-tested)."""
from __future__ import annotations

from bisect import bisect_right
from datetime import date, timedelta
from statistics import fmean

# Calendar-day lookback for each timeframe (1D uses the previous close instead).
TF_DAYS = {"7D": 7, "30D": 30, "90D": 90, "52W": 365}


def pct_change(current: float | None, reference: float | None) -> float | None:
    """(current - reference) / reference * 100, or None if not computable."""
    if current is None or reference is None or reference == 0:
        return None
    return (current - reference) / reference * 100


def day_change(quote: dict | None) -> float | None:
    """1D % change from an LTP V3 quote: last_price vs cp (previous close)."""
    if not quote:
        return None
    return pct_change(quote.get("last_price"), quote.get("cp"))


def derived_change(changes: list[float | None]) -> float | None:
    """Simple average of constituent % changes, ignoring missing values."""
    vals = [c for c in changes if c is not None]
    return fmean(vals) if vals else None


def reference_close(days: list[date], closes: list[float], target: date) -> tuple[date, float] | None:
    """Close on the last trading day on or before `target`.

    `days` must be sorted ascending (and aligned with `closes`). Weekends and
    holidays have no candle, so they fall back to the previous trading day.
    Returns None if the history doesn't reach back to `target`.
    """
    i = bisect_right(days, target)
    if i == 0:
        return None
    return days[i - 1], closes[i - 1]


def period_change(current: float | None, days: list[date], closes: list[float],
                  today: date, tf: str) -> float | None:
    """% change from the reference close (today - N calendar days) to `current`."""
    ref = reference_close(days, closes, today - timedelta(days=TF_DAYS[tf]))
    return pct_change(current, ref[1] if ref else None)
