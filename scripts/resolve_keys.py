"""Step 2: download instrument masters, resolve index keys, print a table.

Each resolved key is also checked with a live LTP call, so a typo in the
config or a stale master can't slip through.
"""
import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.instruments import INDEX_KEYS_FILE, Instruments, ensure_master, resolve_all  # noqa: E402
from app.upstox_client import UpstoxClient  # noqa: E402

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")


async def main() -> int:
    force = "--refresh" in sys.argv
    for ex in ("NSE", "BSE"):
        ensure_master(ex, force=force)
    cfg = resolve_all(Instruments())

    keys = sorted({i.key for items in cfg.values() for i in items if i.key})
    c = UpstoxClient()
    try:
        quotes = await c.ltp(keys)
    finally:
        await c.aclose()

    missing = 0
    for tab, items in cfg.items():
        print(f"\n{tab.upper()} ({len(items)})")
        print(f"  {'Display':24} {'Official name':28} {'Upstox key':32} {'LTP':>10}  Status")
        for i in items:
            q = quotes.get(i.key) if i.key else None
            if i.key is None:
                status, missing = "MISSING -> derived", missing + 1
            elif q is None:
                status, missing = "KEY OK, NO QUOTE", missing + 1
            else:
                status = "ok"
            ltp = f"{q['last_price']:.2f}" if q else "-"
            print(f"  {i.display:24} {i.official:28} {i.key or '-':32} {ltp:>10}  {status}")
    print(f"\nSaved {INDEX_KEYS_FILE.relative_to(Path.cwd()) if INDEX_KEYS_FILE.is_relative_to(Path.cwd()) else INDEX_KEYS_FILE}")
    print(f"{sum(len(v) for v in cfg.values())} indices, {missing} not directly quotable")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
