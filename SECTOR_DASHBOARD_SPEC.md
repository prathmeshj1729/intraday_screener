# Build spec: Personal NSE Sector Performance Dashboard (Upstox)

You are building a **personal, single-user** web app that shows NSE sector performance using my own Upstox account. It runs on my laptop (localhost). It is not a public product: do not add user accounts, sign-up, or any way for other people to see the data.

Read this whole file before writing code. Where this spec and the official Upstox docs disagree, **the Upstox docs win**. Check every endpoint, parameter and response shape against https://upstox.com/developer/api-documentation before relying on it.

---

## 1. What the app does

One page, with:

1. **Two tabs:** `Sectors` and `Broader Indices`.
2. **Timeframe buttons:** `1D`, `7D`, `30D`, `90D`, `52W`. Default `1D`.
3. **Horizontal bar chart** of % change for each index in the active tab over the selected timeframe, sorted best to worst. Green bars for positive values, red for negative. Show the value label on each bar.
4. **Click a bar** to open a **constituents table** beside or below the chart for that index:
   - Columns: Symbol, Company name, LTP, Change % (for the selected timeframe), Volume (1D only)
   - Sortable by any column; default sort is Change % descending
   - Header shows index name, index value and index % change
5. **Charts toggle** (optional, build last): a line chart comparing selected sector indices over the chosen timeframe, normalised to 100 at the start date.
6. **Auto-refresh** every 60 seconds during market hours (09:15–15:30 IST, Mon–Fri). Outside market hours, show the last close and a "Market closed · data as of <time>" badge.
7. A small status line: last refresh time, plus an error banner if the token is invalid or expired.

Use my own clean design. Don't copy any other website's layout text, branding or copy.

---

## 2. Indices to show

### Sectors tab (13)

| Display name | Official NSE index |
|---|---|
| PSU Bank | Nifty PSU Bank |
| Pharma | Nifty Pharma |
| Media & Entertainment | Nifty Media |
| Construction | Nifty Construction |
| Metals | Nifty Metal |
| Automobile | Nifty Auto |
| Consumption | Nifty India Consumption |
| Consumer Goods | Nifty FMCG |
| Bank | Nifty Bank |
| Financial Services | Nifty Financial Services |
| Private Bank | Nifty Private Bank |
| IT | Nifty IT |
| Energy | Nifty Energy |

### Broader Indices tab (11)

Sensex (BSE), Nifty 50, Nifty Bank, Nifty 200, Nifty 500, Nifty Next 50, Nifty Midcap 100, Nifty MidSmallcap 400, Nifty Smallcap 250, Nifty Smallcap 100, Nifty Smallcap 50.

Put both lists in one config file, `config/indices.yaml`, so I can add or remove indices without touching code.

**Important: instrument keys are case- and space-sensitive.** Upstox index keys look like `NSE_INDEX|Nifty 50` and `BSE_INDEX|SENSEX`. Do not guess the keys. Resolve every index name to its exact key from the Upstox instruments master file (or the Instrument Search API) and save the result in `data/index_keys.json`. If an index (for example the newer Nifty Construction) is missing from Upstox, log a warning and compute its % change from its constituents instead (simple average of constituent % changes, with the chart labelled "derived").

---

## 3. Data sources

### 3.1 Auth

- I will put my **Upstox Analytics Token** (read-only, valid 1 year) in a `.env` file as `UPSTOX_ANALYTICS_TOKEN=...`.
- Send it as `Authorization: Bearer <token>` with `Accept: application/json`.
- Never log, print, commit or send the token to the browser. All Upstox calls happen on the backend.
- Create `.env.example` with a placeholder value, and add `.env` to `.gitignore`.
- On a 401 response, show "Token invalid or expired: generate a new Analytics Token" in the UI.

### 3.2 Instrument master

- Download the Upstox NSE instruments JSON (gzipped) and the BSE one if needed for Sensex. Find the current URL on the "Instruments" page of the Upstox docs.
- Use it to map (a) index names to index instrument keys and (b) NSE stock trading symbols to `NSE_EQ|<ISIN>` keys.
- Cache it in `data/` and refresh it once a day on startup if the file is older than 24 hours.

### 3.3 Index constituents

- Source: the official NSE index constituent CSVs from niftyindices.com (one CSV per index, with columns including Company Name, Industry, Symbol, ISIN).
- Write `scripts/update_constituents.py` to download them into `data/constituents/<index-slug>.csv`.
- NSE often blocks scripted downloads. If a download fails, print the exact list of CSVs I need to download by hand, with their page URLs, and read whatever I've put in `data/constituents/`.
- Match constituents to Upstox keys by **ISIN** (preferred) or symbol.
- NSE reviews these indices every few months, so the README must tell me to re-run this script after each review.

### 3.4 Live quotes (1D)

- Use the Upstox **Market Quote** API (V3 OHLC or LTP quotes; check which returns previous close) for all index keys plus all constituent keys.
- Batch requests: the API accepts a limited number of instrument keys per call (500 as of writing; verify), so chunk accordingly.
- 1D % change = `(LTP − previous close) / previous close × 100`.

### 3.5 Historical (7D / 30D / 90D / 52W)

- Use **Historical Candle Data V3** with daily candles: `GET /v3/historical-candle/{instrument_key}/days/1/{to_date}/{from_date}` (verify).
- For each instrument, fetch about 1 year plus a buffer of daily closes **once per day**, then cache it in SQLite at `data/cache.db`.
- % change over N = `(current price − close on reference date) / close on reference date × 100`, where the reference date is the last trading day on or before (today − N calendar days). Use 7, 30, 90 and 365 days.
- "Current price" is the live LTP during market hours and the last close otherwise.
- Respect rate limits: throttle requests (for example with a small concurrency limit) and retry with backoff on HTTP 429. Build the first-time historical cache in the background, and show a progress indicator in the UI.

---

## 4. Tech stack

Keep it simple and local:

- **Backend:** Python 3.11+, FastAPI, httpx (async), SQLite, python-dotenv, PyYAML. Use the official `upstox-python-sdk` only if it makes things simpler; plain HTTP is fine.
- **Frontend:** a single `static/index.html`, plain JavaScript and **Chart.js** from a CDN. No build step.
- Run with one command: `uvicorn app.main:app --reload`, then open http://localhost:8000.

### Backend endpoints (for the frontend)

- `GET /api/indices?tab=sectors|broad&tf=1D|7D|30D|90D|52W` → `[{name, key, value, change_pct, derived}]`
- `GET /api/constituents?index=<slug>&tf=...` → `[{symbol, company, ltp, change_pct, volume}]`
- `GET /api/history?indices=<slug,slug>&tf=...` → normalised series for the comparison chart
- `GET /api/status` → `{market_open, last_refresh, token_ok, cache_progress}`

Cache live quotes in memory for 30–60 seconds so that clicking around doesn't hit Upstox again.

---

## 5. Project layout

```
sector-dashboard/
  app/
    main.py            # FastAPI app, routes, static files
    upstox_client.py   # all Upstox HTTP calls, batching, retries
    instruments.py     # instrument master load and key resolution
    constituents.py    # read constituent CSVs, map to keys
    calc.py            # % change calculations
    cache.py           # SQLite for daily candles
    market_hours.py    # IST market-open check (also handle NSE holidays if easy)
  config/indices.yaml
  data/                # gitignored except .gitkeep
  scripts/update_constituents.py
  static/index.html
  tests/               # unit tests for calc.py and key resolution
  .env.example
  .gitignore
  requirements.txt
  README.md
```

---

## 6. Build order

1. Project skeleton, `.env` loading, a token check against a simple Market Quote call for `NSE_INDEX|Nifty 50`.
2. Instrument master download and index key resolution → print a table of resolved keys and flag any missing ones.
3. Constituent CSV loader and ISIN-to-key mapping → print counts per index and any unmapped stocks.
4. 1D quotes for all indices and constituents → `/api/indices` and `/api/constituents` for 1D.
5. Frontend: tabs, timeframe buttons, bar chart, click to see the table (1D only at first).
6. Historical cache plus the 7D/30D/90D/52W calculations.
7. Auto-refresh, market-hours badge, error banners.
8. Comparison chart (optional).
9. README with setup steps and a "how to refresh constituents" section.

After each step, run it and show me the output before moving on.

---

## 7. Acceptance checks

- The 1D % change for Nifty 50 and Nifty IT matches what the Upstox app shows (within 0.05%).
- Every one of the 24 indices either resolves to a key or is clearly marked "derived".
- Each sector shows the right number of constituents (for example, Nifty IT has 10).
- The token never appears in logs, browser dev tools or git.
- A first run with an empty cache completes without 429 errors.
- Unit tests pass for the % change calculation, including the reference-date fallback over weekends and holidays.

---

## 8. Rules

- Personal use only. Bind the server to `127.0.0.1`, not `0.0.0.0`. Don't add sharing, public hosting or export of Upstox data for others, since Upstox does not allow redistributing its market data.
- Read-only. Don't implement any order placement.
- If something in the Upstox docs differs from this spec, follow the docs and tell me what changed.
