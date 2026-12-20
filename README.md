# NSE Sector Performance Dashboard

A personal, single-user dashboard that shows how NSE sector and broad-market
indices are performing, using your own Upstox account. It runs only on your
laptop at http://localhost:8000.

- **Bars:** % change of every index in the tab over 1D / 7D / 30D / 90D / 52W,
  best to worst. Click a bar to see that index's stocks (sortable table).
- **Compare:** line chart of up to 8 indices, set to 100 at the start of the
  timeframe.
- Refreshes every 60 s during market hours. Outside market hours it shows the
  last close with a "Market closed · data as of …" badge.

Read-only. It never places orders, and it doesn't share or publish data:
Upstox doesn't allow redistributing its market data.

---

## Setup (once)

Needs Python 3.11 or newer.

```bash
cd intraday_screener
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # then paste your token into .env
```

**Token:** in the Upstox developer console, generate an **Analytics Token**
(read-only, valid for one year) and put it in `.env`:

```
UPSTOX_ANALYTICS_TOKEN=eyJ...
```

`.env` is git-ignored. The token is only ever sent to Upstox from the
backend. It is never logged or sent to the browser.

**Check that it works:**

```bash
.venv/bin/python scripts/check_token.py       # token OK + Nifty 50 quote
.venv/bin/python scripts/resolve_keys.py      # every index -> Upstox key, with a live price
.venv/bin/python scripts/update_constituents.py   # download stock lists, map to Upstox
```

## Run

```bash
.venv/bin/uvicorn app.main:app --reload
```

Open http://localhost:8000. Uvicorn listens on `127.0.0.1` by default, so
only your laptop can reach it. Don't add `--host 0.0.0.0`.

`--reload` only restarts on `.py` changes. After editing `config/indices.yaml`
or the stock lists, stop the server (Ctrl+C) and start it again.

**First run of the day:** the server downloads about 13 months of daily
closes for every index and stock (about 530 instruments). On the first ever
run this takes about 90 seconds, and the page shows "Building price history
N/530" until it finishes. 1D works straight away. After that, each day only
the last week is re-fetched.

---

## Deploying (Oracle Cloud, Always Free)

The dashboard runs on an Oracle Cloud Always Free VM (Mumbai): Ubuntu 24.04,
the app as a systemd service on `127.0.0.1:8000`, and **Caddy** in front for
HTTPS (Let's Encrypt, via an `<ip>.sslip.io` hostname) and a username and
password. Only ports 443 and 80 (which redirects to HTTPS) are public; SSH is
allowed only from your network (by default the /16 around your current IP, because mobile carriers rotate addresses; `PREFIX=32` for a fixed connection).

| File | Purpose |
|---|---|
| `deploy/oci_launch.sh` | create the VM, retrying while Mumbai is out of free capacity |
| `deploy/setup.sh` | one-time server setup: packages, service user, venv, stock lists, systemd, Caddy, host firewall |
| `deploy/deploy.sh <ip>` | upload code changes and restart the app (never uploads `.env` or `data/`) |
| `deploy/allow_my_ip.sh` | point the SSH firewall rule at your current network, /16 by default (run automatically by `deploy.sh`) |
| `deploy/Caddyfile.template`, `deploy/intraday-screener.service` | web server and service config |

**Updating the live site** after a code change:

```bash
oci session authenticate --profile-name DEFAULT   # region ap-mumbai-1; or `oci session refresh` if still valid
deploy/deploy.sh <vm-ip>
```

**Refreshing stock lists on the server** after an NSE review:

```bash
ssh -i ~/.ssh/oci_intraday ubuntu@<vm-ip> \
  'sudo -u screener bash -c "cd /opt/intraday-screener && .venv/bin/python scripts/update_constituents.py" && sudo systemctl restart intraday-screener'
```

**Changing the dashboard password:** generate a new bcrypt hash locally (it
prompts twice and prints only the hash; `pip install bcrypt` into `.venv` first):

```bash
.venv/bin/python -c "import bcrypt,getpass; p=getpass.getpass(); assert p==getpass.getpass('Again: '); print(bcrypt.hashpw(p.encode(), bcrypt.gensalt(12)).decode())"
```

Replace the hash in `/etc/caddy/Caddyfile` on the VM, then run
`sudo systemctl reload caddy`.

**Changing the Upstox token on the server:** edit `/opt/intraday-screener/.env`
with `sudo` (keep it mode 600, owned by `screener`). No restart is needed: the
app re-reads `.env` after a rejected token.

**Cost guard:** a budget named `zero-spend-guard` emails you on any actual or
forecast spend. Everything here should stay within Always Free.

---

## Refreshing constituents (do this after every NSE index review)

NSE reviews its indices twice a year, effective around **end of March** and
**end of September**, and sometimes makes changes in between. After each
review, re-download the stock lists and restart the server:

```bash
.venv/bin/python scripts/update_constituents.py
```

The script:

1. Downloads each index's official CSV from niftyindices.com, falling back to
   NSE's archive host, into `data/constituents/<slug>.csv`.
2. Prints, for each index, the number of stocks, how many matched an Upstox
   key (by ISIN, then symbol), and any that didn't.
3. If NSE blocks a download, lists exactly which files to download by hand
   and where to save them.

To check files you've saved by hand without downloading again:
`.venv/bin/python scripts/update_constituents.py --no-download`.

**Downloading a list by hand:** open the index's page on niftyindices.com,
download its constituents CSV, and save it as `data/constituents/<slug>.csv`.
The slug comes from `config/indices.yaml`. Any CSV with a header row
containing an **ISIN** column and a **Symbol** column works, so lists from
BSE work too.

**Sensex:** BSE publishes its stock list, not niftyindices.com, so it isn't
downloaded automatically. Its bar works without it. To get its stock table,
save BSE's Sensex constituents as `data/constituents/sensex.csv`. The stocks
also trade on NSE, so they'll map the same way.

**Unmapped stocks:** a newly listed or renamed stock may not be in the cached
Upstox instrument list yet. Refresh it, then re-run the constituents script:

```bash
.venv/bin/python scripts/resolve_keys.py --refresh
.venv/bin/python scripts/update_constituents.py --no-download
```

---

## Adding or removing an index

Edit `config/indices.yaml`; no code changes are needed. Each entry is:

```yaml
- {slug: it, display: IT, official: Nifty IT, exchange: NSE, csv: ind_niftyitlist.csv}
```

| Field | Meaning |
|---|---|
| `slug` | short id, used in URLs and as `data/constituents/<slug>.csv` |
| `display` | label on the chart |
| `official` | official index name |
| `exchange` | `NSE` or `BSE`: which Upstox instrument list to search |
| `aliases` | other names Upstox uses for the index, e.g. `[Nifty Pvt Bank]` for Nifty Private Bank |
| `csv` | file name on niftyindices.com (omit if you'll supply the list by hand) |

Then run `scripts/resolve_keys.py` and `scripts/update_constituents.py`, and
restart the server. `resolve_keys.py` shows the exact Upstox key it found, or
`MISSING -> derived`. A **derived** index has no Upstox key: the dashboard
shows the simple average of its stocks' % changes, labelled "(derived)".
Derived indices can't appear in the Compare chart.

To find the name Upstox uses for an index, look in the instrument list. For
example, Nifty Private Bank is listed as "Nifty Pvt Bank" and Nifty India
Consumption as "Nifty Consumption". Add that name to `aliases`. Keys are
never guessed: an index resolves only to a key that exists in Upstox's list.

---

## How the numbers are calculated

- **1D:** `(LTP − previous close) / previous close × 100`, from Upstox's LTP
  quote (`last_price` and `cp`).
- **7D / 30D / 90D / 52W:** `(current price − reference close) / reference close × 100`.
  The reference date is the last trading day on or before today minus 7, 30,
  90 or 365 calendar days, so weekends and holidays fall back to the trading
  day before. The current price is the live LTP during market hours, and
  equals the last close after it.
- **Compare:** each line is `price / reference × 100`, using the same
  reference as the bars, so a line's last value is always 100 + the bar's
  % change. 1D lines use 5-minute candles against the previous close.

---

## Troubleshooting

| You see | What to do |
|---|---|
| Red banner: "Token invalid or expired" | Generate a new Analytics Token, paste it into `.env`. No restart needed: the server re-reads `.env` after a rejected token, and the page retries on its own. |
| "Can't reach the dashboard server" | The uvicorn process stopped; start it again. |
| Some bars missing on 7D–52W | Price history is still downloading (see the progress bar), or failed for some instruments. Restart the server to retry. |
| 1D Compare: "no intraday data for <date> from Upstox yet" | Upstox publishes a finished day's 5-minute candles with a delay. It fills in later, and during market hours today's candles come from a different endpoint. |
| A bar can't be clicked / "No constituent list" | Add `data/constituents/<slug>.csv` (see above) and restart. |
| "Market timings unavailable … assuming regular hours" in the log | Upstox's timings call failed. Market hours fall back to Mon–Fri 09:15–15:30 IST, without holidays, until it works again. |

Run the tests with `.venv/bin/python -m pytest`.

---

## Where things are

```
app/
  main.py            FastAPI app: API routes and the static page
  upstox_client.py   all Upstox HTTP calls: auth, batching (500 keys), pacing, retries
  instruments.py     Upstox instrument lists (refreshed daily) and index-key lookup
  constituents.py    read constituent CSVs, map stocks to Upstox keys
  quotes.py          live quotes for everything, cached 45 s
  history.py         background daily-close download into SQLite
  cache.py           SQLite store (data/cache.db)
  calc.py            % change maths
  compare.py         normalised series for the Compare chart
  market_hours.py    market open/closed from Upstox market timings
config/indices.yaml  the indices on each tab
scripts/             check_token, resolve_keys, update_constituents
static/index.html    the page (plain JS + Chart.js from a CDN)
tests/               % change, reference-date fallback, key lookup, market hours
data/                downloads and cache (git-ignored)
```

API, for reference: `/api/indices?tab=sectors|broad&tf=…`,
`/api/constituents?index=<slug>&tf=…`, `/api/history?indices=a,b&tf=…`,
`/api/status`.

---

## Differences from the original spec

| Spec | What was built, and why |
|---|---|
| Project folder `sector-dashboard/` | Built in this folder, which already held `.env`. |
| 13 sectors, including Construction | **21 sector indices**, matching the list used by common sector-performance pages: the spec's 12 (minus Construction), plus Realty, Healthcare, Chemicals, Oil & Gas, EV & New Age Automotive, India Defence, Consumer Durables, Financial Services 25/50 and Capital Markets. Upstox has no Nifty Construction index. |
| Market Quote "V3 OHLC or LTP" | **LTP V3**, which returns the previous close (`cp`) and volume directly. OHLC V3's docs are ambiguous about whether `prev_ohlc` is the previous session or the previous minute. |
| Quote responses keyed by instrument key | Upstox keys responses as `NSE_INDEX:Nifty 50` (colon). They're matched back to the requested key using the `instrument_token` field. |
| NSE holidays "if easy" | Uses Upstox's market-timings API (`/v2/market/timings/{date}`), which covers holidays and special sessions such as a Sunday budget day. |
| Sensex constituents | Not on niftyindices.com; add BSE's list by hand (see above). |
| `/api/indices` rows | Also return `slug`, `official` and `has_constituents`, which the page needs. |
| `/api/status` | Also returns `data_as_of`, `session_today` and `http_429`, a count of rate-limit responses that should stay at 0. |

Upstox data quirks you may notice:

- **Daily candles lag:** the newest daily candle can be a day or two behind,
  and which day comes back depends on the date range requested. The
  calculations don't depend on it: reference dates are at least 7 days back,
  and the current price comes from the live quote.
- **Index volume:** indices report 0, so Volume is shown for stocks only, and
  only on 1D.
- **Rate limits:** 50 requests/s, 500/min and 2,000 per 30 min. Requests are
  spaced 0.15 s apart, about 400/min, and retried with backoff on HTTP 429.
