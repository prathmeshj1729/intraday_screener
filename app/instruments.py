"""Upstox instrument master: download/cache, index key resolution, equity lookup."""
from __future__ import annotations

import gzip
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import yaml

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CONFIG = ROOT / "config" / "indices.yaml"
INDEX_KEYS_FILE = DATA / "index_keys.json"

# From the Upstox docs "Instruments" page (per-exchange JSON, gzipped).
MASTER_URL = "https://assets.upstox.com/market-quote/instruments/exchange/{exch}.json.gz"
MAX_AGE_S = 24 * 3600


def norm(s: str) -> str:
    """Case- and whitespace-insensitive form, used only for matching names."""
    return " ".join(s.split()).casefold()


@dataclass
class IndexDef:
    slug: str
    display: str
    official: str
    exchange: str
    tab: str
    aliases: list[str] = field(default_factory=list)
    csv: str | None = None  # constituent file name on niftyindices.com
    key: str | None = None  # exact Upstox key, or None if derived

    @property
    def derived(self) -> bool:
        return self.key is None


def load_config() -> dict[str, list[IndexDef]]:
    cfg = yaml.safe_load(CONFIG.read_text())
    return {
        tab: [IndexDef(tab=tab, aliases=e.pop("aliases", []) or [], **e) for e in entries]
        for tab, entries in cfg.items()
    }


def master_path(exch: str) -> Path:
    return DATA / f"instruments_{exch}.json.gz"


def ensure_master(exch: str, force: bool = False) -> Path:
    """Download the instrument master if missing or older than 24 hours."""
    p = master_path(exch)
    if not force and p.exists() and time.time() - p.stat().st_mtime < MAX_AGE_S:
        return p
    url = MASTER_URL.format(exch=exch)
    log.info("Downloading %s instrument master", exch)
    try:
        r = httpx.get(url, timeout=60, follow_redirects=True)
        r.raise_for_status()
    except httpx.HTTPError as e:
        if p.exists():
            log.warning("Master download failed (%s); using cached copy", e)
            return p
        raise
    DATA.mkdir(exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_bytes(r.content)
    tmp.replace(p)
    return p


def load_master(exch: str) -> list[dict]:
    with gzip.open(ensure_master(exch)) as f:
        return json.load(f)


class Instruments:
    """In-memory lookups built from the NSE (and BSE) master files."""

    def __init__(self, exchanges: tuple[str, ...] = ("NSE", "BSE"),
                 rows_by_exchange: dict[str, list[dict]] | None = None):
        """Loads the cached master files, or uses `rows_by_exchange` (tests)."""
        self.index_rows: dict[str, list[dict]] = {}  # exch -> index rows
        self.eq_by_isin: dict[str, dict] = {}
        self.eq_by_symbol: dict[str, dict] = {}
        if rows_by_exchange is not None:
            exchanges = tuple(rows_by_exchange)
        for exch in exchanges:
            rows = rows_by_exchange[exch] if rows_by_exchange is not None else load_master(exch)
            self.index_rows[exch] = [r for r in rows if r.get("instrument_type") == "INDEX"]
            if exch == "NSE":
                for r in rows:
                    if r.get("segment") == "NSE_EQ" and r.get("isin"):
                        self.eq_by_isin.setdefault(r["isin"], r)
                        if r.get("instrument_type") == "EQ":
                            self.eq_by_symbol[r["trading_symbol"].upper()] = r

    def resolve_index(self, idx: IndexDef) -> str | None:
        """Exact Upstox key for an index, matching `name` then `trading_symbol`."""
        wanted = [norm(n) for n in [idx.official, *idx.aliases]]
        rows = self.index_rows.get(idx.exchange, [])
        for field_ in ("name", "trading_symbol"):
            by = {norm(r[field_]): r for r in rows if r.get(field_)}
            for w in wanted:
                if w in by:
                    return by[w]["instrument_key"]
        return None

    def equity_key(self, isin: str | None = None, symbol: str | None = None) -> dict | None:
        if isin and isin in self.eq_by_isin:
            return self.eq_by_isin[isin]
        if symbol and symbol.upper() in self.eq_by_symbol:
            return self.eq_by_symbol[symbol.upper()]
        return None


def resolve_all(inst: Instruments) -> dict[str, list[IndexDef]]:
    """Resolve every configured index, save data/index_keys.json, warn on misses."""
    cfg = load_config()
    out: dict[str, dict] = {}
    for tab, items in cfg.items():
        for idx in items:
            idx.key = inst.resolve_index(idx)
            if idx.key is None:
                log.warning("Index %r not found in Upstox %s master: will be derived from constituents",
                            idx.official, idx.exchange)
            out.setdefault(tab, {})[idx.slug] = {"official": idx.official, "key": idx.key}
    INDEX_KEYS_FILE.write_text(json.dumps(out, indent=2))
    return cfg


def load_index_keys() -> dict[str, list[IndexDef]]:
    """Config with keys filled from data/index_keys.json (resolving if needed)."""
    cfg = load_config()
    if not INDEX_KEYS_FILE.exists():
        return resolve_all(Instruments())
    saved = json.loads(INDEX_KEYS_FILE.read_text())
    for tab, items in cfg.items():
        for idx in items:
            idx.key = saved.get(tab, {}).get(idx.slug, {}).get("key")
    return cfg
