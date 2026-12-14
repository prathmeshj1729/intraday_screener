from datetime import date, datetime

from app.market_hours import IST, fallback_session, is_open, last_close


def at(y, m, d, hh, mm):
    return datetime(y, m, d, hh, mm, tzinfo=IST)


# Mon 2026-12-14 normal, Tue 15th normal, Fri 25th Christmas holiday.
SESSIONS = {
    date(2026, 12, 11): fallback_session(date(2026, 12, 11)),  # Fri
    date(2026, 12, 14): fallback_session(date(2026, 12, 14)),
    date(2026, 12, 15): fallback_session(date(2026, 12, 15)),
    date(2026, 12, 24): fallback_session(date(2026, 12, 24)),
    date(2026, 12, 25): None,
}


def session_for(d):
    return SESSIONS.get(d)  # anything not listed: closed


def test_open_during_session_boundaries_inclusive():
    s = SESSIONS[date(2026, 12, 15)]
    assert not is_open(at(2026, 12, 15, 9, 14), s)
    assert is_open(at(2026, 12, 15, 9, 15), s)
    assert is_open(at(2026, 12, 15, 15, 30), s)
    assert not is_open(at(2026, 12, 15, 15, 31), s)


def test_closed_on_weekend_and_holiday():
    assert fallback_session(date(2026, 12, 19)) is None  # Saturday
    assert not is_open(at(2026, 12, 25, 11, 0), SESSIONS[date(2026, 12, 25)])


def test_last_close_before_open_is_previous_day():
    assert last_close(at(2026, 12, 15, 8, 0), session_for) == at(2026, 12, 14, 15, 30)


def test_last_close_after_close_is_today():
    assert last_close(at(2026, 12, 15, 18, 0), session_for) == at(2026, 12, 15, 15, 30)


def test_last_close_on_monday_morning_is_friday():
    assert last_close(at(2026, 12, 14, 9, 0), session_for) == at(2026, 12, 11, 15, 30)


def test_last_close_on_holiday_is_previous_session():
    assert last_close(at(2026, 12, 25, 12, 0), session_for) == at(2026, 12, 24, 15, 30)
