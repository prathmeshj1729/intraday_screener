"""Live quote snapshot for every index and constituent, cached in memory."""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone

from app.upstox_client import UpstoxClient

CACHE_TTL_S = 45


class QuoteCache:
    def __init__(self, client: UpstoxClient, keys: list[str]):
        self._client = client
        self._keys = keys
        self._lock = asyncio.Lock()
        self._data: dict[str, dict] = {}
        self._fetched_at = 0.0
        self.last_refresh: datetime | None = None

    async def get(self) -> dict[str, dict]:
        """All quotes keyed by instrument key; refetched at most every 45 s."""
        async with self._lock:  # concurrent requests share one fetch
            if time.monotonic() - self._fetched_at > CACHE_TTL_S:
                self._data = await self._client.ltp(self._keys)
                self._fetched_at = time.monotonic()
                self.last_refresh = datetime.now(timezone.utc)
            return self._data
