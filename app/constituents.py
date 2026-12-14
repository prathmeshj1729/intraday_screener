"""Read index constituent CSVs and map each stock to its Upstox NSE_EQ key."""
from __future__ import annotations

import csv
import logging
from dataclasses import dataclass
from pathlib import Path

from app.instruments import DATA, IndexDef, Instruments

log = logging.getLogger(__name__)

CONST_DIR = DATA / "constituents"

# Column names differ slightly between NSE and BSE files; accept common variants.
_COLS = {
    "company": ("company name", "security name", "company", "name"),
    "symbol": ("symbol", "security id", "scrip id", "ticker"),
    "isin": ("isin code", "isin", "isin no", "isin number"),
    "industry": ("industry", "sector"),
}


@dataclass
class Constituent:
    symbol: str
    company: str
    isin: str | None
    industry: str | None
    key: str | None  # NSE_EQ|<ISIN>, or None if unmapped


def csv_path(slug: str) -> Path:
    return CONST_DIR / f"{slug}.csv"


def is_valid_csv(text: str) -> bool:
    """True if this looks like a constituent CSV (not an HTML error page)."""
    head = text.lstrip("﻿").lstrip()[:500].lower()
    if head.startswith("<"):
        return False
    first = head.splitlines()[0] if head else ""
    return "isin" in first and ("symbol" in first or "security" in first)


def _pick(row: dict, field: str) -> str | None:
    lower = {(k or "").strip().lower(): v for k, v in row.items()}
    for name in _COLS[field]:
        v = lower.get(name)
        if v and v.strip():
            return v.strip()
    return None


def read_csv(slug: str) -> list[dict] | None:
    p = csv_path(slug)
    if not p.exists():
        return None
    text = p.read_text(encoding="utf-8-sig", errors="replace")
    if not is_valid_csv(text):
        log.warning("%s is not a valid constituent CSV; ignoring it", p.name)
        return None
    return list(csv.DictReader(text.splitlines()))


def load_constituents(idx: IndexDef, inst: Instruments) -> list[Constituent] | None:
    """Constituents mapped by ISIN (preferred) or symbol. None if no CSV yet."""
    rows = read_csv(idx.slug)
    if rows is None:
        return None
    out = []
    for r in rows:
        symbol, isin = _pick(r, "symbol"), _pick(r, "isin")
        if not (symbol or isin):
            continue
        hit = inst.equity_key(isin=isin, symbol=symbol)
        out.append(Constituent(
            symbol=symbol or (hit or {}).get("trading_symbol", "?"),
            company=_pick(r, "company") or (hit or {}).get("name", ""),
            isin=isin,
            industry=_pick(r, "industry"),
            key=hit["instrument_key"] if hit else None,
        ))
    return out
