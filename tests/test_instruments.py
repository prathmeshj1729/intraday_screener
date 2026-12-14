from app.instruments import IndexDef, Instruments

NSE_ROWS = [
    {"segment": "NSE_INDEX", "instrument_type": "INDEX", "name": "Nifty 50",
     "trading_symbol": "NIFTY", "instrument_key": "NSE_INDEX|Nifty 50"},
    {"segment": "NSE_INDEX", "instrument_type": "INDEX", "name": "Nifty Pvt Bank",
     "trading_symbol": "NIFTY PVT BANK", "instrument_key": "NSE_INDEX|Nifty Pvt Bank"},
    {"segment": "NSE_INDEX", "instrument_type": "INDEX", "name": "NIFTY MIDCAP 100",
     "trading_symbol": "NIFTY MIDCAP 100", "instrument_key": "NSE_INDEX|NIFTY MIDCAP 100"},
    {"segment": "NSE_EQ", "instrument_type": "EQ", "name": "INFOSYS LIMITED", "isin": "INE009A01021",
     "trading_symbol": "INFY", "instrument_key": "NSE_EQ|INE009A01021"},
]
BSE_ROWS = [
    {"segment": "BSE_INDEX", "instrument_type": "INDEX", "name": "BSE SENSEX",
     "trading_symbol": "SENSEX", "instrument_key": "BSE_INDEX|SENSEX"},
]
INST = Instruments(rows_by_exchange={"NSE": NSE_ROWS, "BSE": BSE_ROWS})


def idx(official, exchange="NSE", aliases=()):
    return IndexDef(slug="x", display="x", official=official, exchange=exchange, tab="t", aliases=list(aliases))


def test_exact_name_keeps_upstox_casing():
    assert INST.resolve_index(idx("Nifty 50")) == "NSE_INDEX|Nifty 50"


def test_case_and_space_insensitive_match_returns_exact_key():
    assert INST.resolve_index(idx("Nifty  Midcap 100")) == "NSE_INDEX|NIFTY MIDCAP 100"


def test_alias_used_when_official_name_differs():
    assert INST.resolve_index(idx("Nifty Private Bank")) is None
    assert INST.resolve_index(idx("Nifty Private Bank", aliases=["Nifty Pvt Bank"])) == "NSE_INDEX|Nifty Pvt Bank"


def test_matches_trading_symbol_and_respects_exchange():
    assert INST.resolve_index(idx("SENSEX", exchange="BSE")) == "BSE_INDEX|SENSEX"
    assert INST.resolve_index(idx("SENSEX", exchange="NSE")) is None


def test_unknown_index_is_none():
    assert INST.resolve_index(idx("Nifty Construction")) is None


def test_equity_lookup_by_isin_then_symbol():
    assert INST.equity_key(isin="INE009A01021")["instrument_key"] == "NSE_EQ|INE009A01021"
    assert INST.equity_key(isin="BADISIN", symbol="infy")["instrument_key"] == "NSE_EQ|INE009A01021"
    assert INST.equity_key(isin="BADISIN", symbol="NOPE") is None
