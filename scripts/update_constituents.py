"""Download official index constituent CSVs into data/constituents/<slug>.csv,
then report how many stocks each index has and any that don't map to Upstox.

Re-run after every NSE index review (usually March and September), or
whenever you add an index to config/indices.yaml.

    .venv/bin/python scripts/update_constituents.py            # download + report
    .venv/bin/python scripts/update_constituents.py --no-download   # report only

If NSE blocks a download, the script lists the files to fetch by hand.
"""
import logging
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.constituents import CONST_DIR, csv_path, is_valid_csv, load_constituents  # noqa: E402
from app.instruments import Instruments, load_index_keys  # noqa: E402

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

SOURCES = [
    "https://niftyindices.com/IndexConstituent/{csv}",
    "https://nsearchives.nseindia.com/content/indices/{csv}",
]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "text/csv,*/*",
}
NSE_PAGES = "https://niftyindices.com/indices/equity/sectoral-indices  (or broad-based-indices)"
BSE_PAGE = "https://www.bseindia.com/sensex/IndexHighlight.html (Sensex > constituents)"


def download(csv_name: str, client: httpx.Client) -> str | None:
    for tmpl in SOURCES:
        try:
            r = client.get(tmpl.format(csv=csv_name))
        except httpx.HTTPError:
            continue
        if r.status_code == 200 and is_valid_csv(r.text):
            return r.text
    return None


def main() -> int:
    cfg = load_index_keys()
    # Unique indices across tabs (Nifty Bank appears in both).
    indices = list({i.slug: i for items in cfg.values() for i in items}.values())

    manual = []
    if "--no-download" not in sys.argv:
        CONST_DIR.mkdir(parents=True, exist_ok=True)
        with httpx.Client(headers=HEADERS, timeout=20, follow_redirects=True) as client:
            for idx in indices:
                if not idx.csv:
                    manual.append(idx)
                    continue
                text = download(idx.csv, client)
                if text is None:
                    manual.append(idx)
                    print(f"  FAILED   {idx.official}")
                else:
                    csv_path(idx.slug).write_text(text)
                    print(f"  saved    {idx.official} -> data/constituents/{idx.slug}.csv")
                time.sleep(0.5)

    inst = Instruments()
    print(f"\n  {'Index':28} {'Stocks':>6} {'Mapped':>6}  Unmapped")
    problems = 0
    for idx in indices:
        cons = load_constituents(idx, inst)
        if cons is None:
            print(f"  {idx.official:28} {'-':>6} {'-':>6}  NO CSV in data/constituents/{idx.slug}.csv")
            problems += 1
            if idx not in manual:
                manual.append(idx)
            continue
        unmapped = [c.symbol for c in cons if c.key is None]
        problems += bool(unmapped)
        print(f"  {idx.official:28} {len(cons):>6} {len(cons) - len(unmapped):>6}  "
              f"{', '.join(unmapped) if unmapped else ''}")

    missing_now = [i for i in manual if load_constituents(i, inst) is None]
    if missing_now:
        print("\nDownload these by hand and save them under data/constituents/:")
        for idx in missing_now:
            where = BSE_PAGE if idx.exchange == "BSE" else NSE_PAGES
            hint = f" (tried {idx.csv})" if idx.csv else ""
            print(f"  - {idx.official}{hint}\n      save as: data/constituents/{idx.slug}.csv\n      from:    {where}")
        print("  The file needs a header row with an ISIN column and a Symbol column.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
