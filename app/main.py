"""FastAPI app. Run: uvicorn app.main:app --reload   (binds 127.0.0.1 by default)"""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.calc import day_change, derived_change
from app.compare import IntradayCache, daily_series, fmt_day, fmt_time, merge, normalise
from app.history import History, today_ist
from app.market_hours import CLOSE, IST, MarketClock
from app.constituents import Constituent, load_constituents
from app.instruments import ROOT, IndexDef, Instruments, ensure_master, resolve_all
from app.quotes import QuoteCache
from app.upstox_client import TokenError, UpstoxClient, UpstoxError

TIMEFRAMES = ("1D", "7D", "30D", "90D", "52W")
TABS = {"sectors": "sectors", "broad": "broad"}


class Registry:
    """Indices (by tab and slug) and their mapped constituents."""

    def __init__(self):
        for ex in ("NSE", "BSE"):
            ensure_master(ex)  # re-downloads if older than 24 h
        inst = Instruments()
        self.tabs: dict[str, list[IndexDef]] = resolve_all(inst)
        self.by_slug: dict[str, IndexDef] = {i.slug: i for items in self.tabs.values() for i in items}
        self.constituents: dict[str, list[Constituent]] = {}
        for slug, idx in self.by_slug.items():
            cons = load_constituents(idx, inst)
            if cons is not None:
                self.constituents[slug] = cons

    def all_keys(self) -> list[str]:
        keys = {i.key for i in self.by_slug.values() if i.key}
        keys |= {c.key for cons in self.constituents.values() for c in cons if c.key}
        return sorted(keys)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.upstox = UpstoxClient()
    app.state.reg = Registry()
    app.state.quotes = QuoteCache(app.state.upstox, app.state.reg.all_keys())
    app.state.token_ok = None
    app.state.history = History(app.state.upstox, app.state.reg.all_keys())
    app.state.history.ensure_fresh()  # background: first run builds ~1 year of closes
    app.state.clock = MarketClock(app.state.upstox)
    app.state.intraday = IntradayCache(app.state.upstox)
    yield
    await app.state.upstox.aclose()


app = FastAPI(title="Sector Dashboard (personal)", lifespan=lifespan)


@app.middleware("http")
async def no_cache(request: Request, call_next):
    """Always revalidate the page and API data, so edits and refreshes show up."""
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.exception_handler(TokenError)
async def token_error(request: Request, exc: TokenError):
    request.app.state.token_ok = False
    return JSONResponse(status_code=401, content={"error": "token", "detail": str(exc)})


@app.exception_handler(UpstoxError)
async def upstox_error(request: Request, exc: UpstoxError):
    return JSONResponse(status_code=502, content={"error": "upstox", "detail": str(exc)})


def _check_tf(tf: str) -> None:
    if tf not in TIMEFRAMES:
        raise HTTPException(400, f"tf must be one of {', '.join(TIMEFRAMES)}")
    if tf != "1D":
        app.state.history.ensure_fresh()  # no-op unless a new day has started


def _change(key: str | None, quote: dict | None, tf: str) -> float | None:
    """% change over tf. Current price is the LTP, which equals the last close
    outside market hours."""
    if tf == "1D":
        return day_change(quote)
    return app.state.history.change(key, (quote or {}).get("last_price"), tf)


async def _quotes() -> dict[str, dict]:
    q = await app.state.quotes.get()
    app.state.token_ok = True
    return q


def _constituent_rows(slug: str, quotes: dict, tf: str) -> list[dict]:
    rows = []
    for c in app.state.reg.constituents.get(slug, []):
        q = quotes.get(c.key) if c.key else None
        rows.append({
            "symbol": c.symbol,
            "company": c.company,
            "ltp": q.get("last_price") if q else None,
            "change_pct": _change(c.key, q, tf),
            "volume": (q.get("volume") if q else None) if tf == "1D" else None,
        })
    return rows


@app.get("/api/indices")
async def indices(tab: str = Query("sectors"), tf: str = Query("1D")):
    if tab not in TABS:
        raise HTTPException(400, "tab must be 'sectors' or 'broad'")
    _check_tf(tf)
    quotes = await _quotes()
    out = []
    for idx in app.state.reg.tabs[tab]:
        if idx.key:
            q = quotes.get(idx.key)
            value, chg = (q or {}).get("last_price"), _change(idx.key, q, tf)
        else:
            value = None
            chg = derived_change([r["change_pct"] for r in _constituent_rows(idx.slug, quotes, tf)])
        out.append({"slug": idx.slug, "name": idx.display, "official": idx.official,
                    "key": idx.key, "value": value, "change_pct": chg, "derived": idx.derived,
                    "has_constituents": idx.slug in app.state.reg.constituents})
    out.sort(key=lambda r: (r["change_pct"] is None, -(r["change_pct"] or 0)))
    return out


@app.get("/api/constituents")
async def constituents(index: str = Query(...), tf: str = Query("1D")):
    if index not in app.state.reg.by_slug:
        raise HTTPException(404, f"unknown index '{index}'")
    _check_tf(tf)
    if index not in app.state.reg.constituents:
        raise HTTPException(404, f"no constituent list for '{index}': add data/constituents/{index}.csv")
    rows = _constituent_rows(index, await _quotes(), tf)
    rows.sort(key=lambda r: (r["change_pct"] is None, -(r["change_pct"] or 0)))
    return rows


MAX_COMPARE = 8  # one colour per line from the 8-slot categorical palette


@app.get("/api/history")
async def history(indices: str = Query(...), tf: str = Query("30D")):
    """Normalised series (start = 100) for the comparison chart."""
    slugs = [s for s in dict.fromkeys(indices.split(",")) if s]
    unknown = [s for s in slugs if s not in app.state.reg.by_slug]
    if unknown:
        raise HTTPException(404, f"unknown index: {', '.join(unknown)}")
    if not slugs or len(slugs) > MAX_COMPARE:
        raise HTTPException(400, f"pick between 1 and {MAX_COMPARE} indices")
    _check_tf(tf)
    quotes = await _quotes()
    market = await app.state.clock.status()
    as_of = (datetime.fromisoformat(market["data_as_of"]).date()
             if market.get("data_as_of") else today_ist())

    picked = [app.state.reg.by_slug[s] for s in slugs]
    missing = [{"slug": i.slug, "reason": "no Upstox index key (derived)"} for i in picked if not i.key]
    picked = [i for i in picked if i.key]
    raw: dict[str, dict] = {}
    if tf == "1D":
        live = bool(market.get("market_open"))
        candles = await app.state.intraday.many([i.key for i in picked], as_of, live)
        for i in picked:
            q = quotes.get(i.key) or {}
            cp, ltp = q.get("cp"), q.get("last_price")
            rows = candles.get(i.key) or []
            if not rows or not cp:
                missing.append({"slug": i.slug, "reason": f"no intraday data for {as_of:%d %b} from Upstox yet"})
                continue
            # End on the LTP: NSE's official close is set after the last 5-min bar,
            # and during the session the LTP is newer than the last bar.
            end = datetime.now(IST) if live else datetime.combine(as_of, CLOSE, IST)
            rows = [r for r in rows if r[0] < end] + ([(end, ltp)] if ltp else [])
            raw[i.slug] = dict(zip([t for t, _ in rows], normalise([c for _, c in rows], cp)))
        labels, values = merge(raw, fmt_time)
        base = "Previous close = 100"
    else:
        for i in picked:
            ser = daily_series(app.state.history, i.key, (quotes.get(i.key) or {}).get("last_price"),
                               as_of, today_ist(), tf)
            if ser is None:
                missing.append({"slug": i.slug, "reason": "price history not loaded yet"})
                continue
            ref_close, points = ser
            days = sorted(points)
            raw[i.slug] = dict(zip(days, normalise([points[d] for d in days], ref_close)))
        labels, values = merge(raw, fmt_day)
        base = f"Close on {labels[0]} = 100" if labels else ""

    series = []
    for i in picked:
        if i.slug not in values:
            continue
        vals = values[i.slug]
        last = next((v for v in reversed(vals) if v is not None), None)
        series.append({"slug": i.slug, "name": i.display, "official": i.official, "values": vals,
                       "change_pct": None if last is None else round(last - 100, 4)})
    return {"tf": tf, "session": as_of.isoformat(), "base": base, "labels": labels,
            "series": series, "missing": missing}


@app.get("/api/status")
async def status():
    lr = app.state.quotes.last_refresh
    try:
        market = await app.state.clock.status()
    except TokenError:
        app.state.token_ok = False
        market = {"market_open": None, "data_as_of": None, "session_today": None}
    except UpstoxError:
        market = {"market_open": None, "data_as_of": None, "session_today": None}
    return {
        **market,
        "last_refresh": lr.isoformat() if lr else None,
        "token_ok": app.state.token_ok,
        "cache_progress": app.state.history.progress,
        "http_429": app.state.upstox.count_429,
    }


# Static frontend last, so /api/* routes take precedence.
app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="static")
