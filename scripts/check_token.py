"""Step 1 check: fetch an LTP quote for Nifty 50 to confirm the token works."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.upstox_client import TokenError, UpstoxClient  # noqa: E402

KEY = "NSE_INDEX|Nifty 50"


async def main() -> int:
    c = UpstoxClient()
    try:
        q = await c.ltp([KEY])
    except TokenError as e:
        print(f"FAIL: {e}")
        return 1
    finally:
        await c.aclose()
    if KEY not in q:
        print(f"Token OK, but no quote returned for {KEY}: {list(q)}")
        return 1
    d = q[KEY]
    lp, cp = d["last_price"], d.get("cp")
    chg = (lp - cp) / cp * 100 if cp else float("nan")
    print(f"Token OK. {KEY}: LTP {lp}  prev close {cp}  1D change {chg:+.2f}%")
    print(f"Raw fields returned: {sorted(d)}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
