from datetime import date

import pytest

from app.calc import day_change, derived_change, pct_change, period_change, reference_close

# Trading days around a weekend and a mid-week holiday (Wed 2026-01-14).
DAYS = [
    date(2026, 1, 8),   # Thu
    date(2026, 1, 9),   # Fri
    date(2026, 1, 12),  # Mon
    date(2026, 1, 13),  # Tue
    # Wed 14th: holiday, no candle
    date(2026, 1, 15),  # Thu
    date(2026, 1, 16),  # Fri
]
CLOSES = [100.0, 101.0, 102.0, 103.0, 104.0, 105.0]


def test_pct_change_basic():
    assert pct_change(110, 100) == pytest.approx(10.0)
    assert pct_change(90, 100) == pytest.approx(-10.0)


@pytest.mark.parametrize("cur,ref", [(None, 100), (100, None), (100, 0)])
def test_pct_change_uncomputable(cur, ref):
    assert pct_change(cur, ref) is None


def test_day_change_uses_cp():
    assert day_change({"last_price": 25931.5, "cp": 25921.8}) == pytest.approx(0.03742, abs=1e-4)
    assert day_change(None) is None
    assert day_change({"last_price": 10}) is None


def test_derived_change_ignores_missing():
    assert derived_change([1.0, None, 3.0]) == pytest.approx(2.0)
    assert derived_change([None, None]) is None


def test_reference_on_trading_day():
    assert reference_close(DAYS, CLOSES, date(2026, 1, 12)) == (date(2026, 1, 12), 102.0)


@pytest.mark.parametrize("target", [date(2026, 1, 10), date(2026, 1, 11)])  # Sat, Sun
def test_reference_weekend_falls_back_to_friday(target):
    assert reference_close(DAYS, CLOSES, target) == (date(2026, 1, 9), 101.0)


def test_reference_holiday_falls_back_to_previous_day():
    assert reference_close(DAYS, CLOSES, date(2026, 1, 14)) == (date(2026, 1, 13), 103.0)


def test_reference_before_history_is_none():
    assert reference_close(DAYS, CLOSES, date(2026, 1, 7)) is None
    assert reference_close([], [], date(2026, 1, 7)) is None


def test_period_change_7d_over_weekend():
    # Today Sun 18th -> reference Sun 11th -> falls back to Fri 9th (101).
    assert period_change(105.0, DAYS, CLOSES, date(2026, 1, 18), "7D") == pytest.approx((105 - 101) / 101 * 100)


def test_period_change_7d_reference_is_holiday():
    # Today Wed 21st -> reference Wed 14th (holiday) -> Tue 13th (103).
    assert period_change(106.0, DAYS, CLOSES, date(2026, 1, 21), "7D") == pytest.approx((106 - 103) / 103 * 100)


def test_period_change_without_enough_history():
    assert period_change(105.0, DAYS, CLOSES, date(2026, 1, 16), "30D") is None


def test_compare_line_ends_at_bar_value():
    """The comparison chart's last point must equal the bar chart's % change."""
    from app.compare import normalise
    ref = reference_close(DAYS, CLOSES, date(2026, 1, 11))  # 7D from Sun 18th
    last = normalise([105.0], ref[1])[0]
    bar = period_change(105.0, DAYS, CLOSES, date(2026, 1, 18), "7D")
    assert last - 100 == pytest.approx(bar, abs=1e-3)
