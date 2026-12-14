"""All Upstox HTTP calls: auth, batching, throttling, retries.

The token is read from the environment and only ever placed in the
Authorization header. It is never logged, printed or returned to callers.
"""
from __future__ import annotations

import asyncio
import logging
import os
import random
from pathlib import Path

import httpx
from dotenv import load_dotenv

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

BASE_URL = "https://api.upstox.com"
MAX_KEYS_PER_QUOTE = 500  # per Upstox LTP/OHLC V3 docs
# Upstox limits: 50/s, 500/min, 2000/30 min. One request every 0.15 s is
# 400/min, which leaves headroom for quote calls during the first history build.
MIN_INTERVAL_S = 0.15


class TokenError(Exception):
    """Raised on HTTP 401: the Analytics Token is invalid or expired."""

    def __str__(self) -> str:  # never include response bodies / headers
        return "Token invalid or expired: generate a new Analytics Token"


class UpstoxError(Exception):
    pass


def _token() -> str:
    tok = os.getenv("UPSTOX_ANALYTICS_TOKEN", "").strip()
    if not tok:
        raise TokenError()
    return tok


class UpstoxClient:
    def __init__(self, concurrency: int = 3, max_retries: int = 5):
        self._sem = asyncio.Semaphore(concurrency)
        self._max_retries = max_retries
        self._pace_lock = asyncio.Lock()
        self._next_slot = 0.0
        self.count_429 = 0  # surfaced in /api/status
        self._client = httpx.AsyncClient(
            base_url=BASE_URL,
            timeout=httpx.Timeout(20.0),
            headers={"Accept": "application/json"},
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _pace(self) -> None:
        """Space requests at least MIN_INTERVAL_S apart (across all callers)."""
        async with self._pace_lock:
            loop = asyncio.get_running_loop()
            wait = self._next_slot - loop.time()
            if wait > 0:
                await asyncio.sleep(wait)
            self._next_slot = loop.time() + MIN_INTERVAL_S

    async def _get(self, path: str, params: dict | None = None) -> dict:
        headers = {"Authorization": f"Bearer {_token()}"}
        delay = 1.0
        for attempt in range(self._max_retries + 1):
            async with self._sem:
                await self._pace()
                try:
                    r = await self._client.get(path, params=params, headers=headers)
                except httpx.TransportError as e:
                    if attempt == self._max_retries:
                        raise UpstoxError(f"network error: {type(e).__name__}") from None
                    r = None
            if r is not None:
                if r.status_code == 401:
                    # Re-read .env so a new token pasted there works without a restart.
                    load_dotenv(ROOT / ".env", override=True)
                    raise TokenError()
                if r.status_code == 429 or r.status_code >= 500:
                    if r.status_code == 429:
                        self.count_429 += 1
                    if attempt == self._max_retries:
                        raise UpstoxError(f"HTTP {r.status_code} after retries on {path}")
                    log.info("HTTP %s on %s, retrying in %.1fs", r.status_code, path, delay)
                elif r.status_code >= 400:
                    raise UpstoxError(f"HTTP {r.status_code} on {path}: {r.text[:300]}")
                else:
                    return r.json()
            await asyncio.sleep(delay + random.uniform(0, 0.3))
            delay = min(delay * 2, 30)
        raise UpstoxError("unreachable")

    async def ltp(self, keys: list[str]) -> dict[str, dict]:
        """LTP V3 quotes for many keys, chunked by 500.

        Returns {instrument_key (pipe form): {last_price, cp, volume, ltq}}.
        Responses are keyed by a colon-form symbol, so we re-key them using
        the `instrument_token` field, which is in the pipe form we requested.
        """
        out: dict[str, dict] = {}
        chunks = [keys[i:i + MAX_KEYS_PER_QUOTE] for i in range(0, len(keys), MAX_KEYS_PER_QUOTE)]
        results = await asyncio.gather(*[
            self._get("/v3/market-quote/ltp", {"instrument_key": ",".join(c)}) for c in chunks
        ])
        for res in results:
            for _, q in (res.get("data") or {}).items():
                tok = q.get("instrument_token")
                if tok:
                    out[tok] = q
        return out

    async def daily_candles(self, key: str, from_date: str, to_date: str) -> list[list]:
        """Historical Candle V3, daily. Returns raw candle rows."""
        res = await self._get(f"/v3/historical-candle/{key}/days/1/{to_date}/{from_date}")
        return (res.get("data") or {}).get("candles") or []
