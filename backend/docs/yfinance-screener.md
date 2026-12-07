# yfinance Screener Method

This method uses `yfinance`'s equity screener to retrieve quote data for the
symbols in `backend/config/filterTicker.json`. It does not scrape Yahoo Finance page
HTML and does not make a separate `Ticker.info` request for each symbol.

## Retrieval flow

1. Read the JSON `symbols` array. Symbols are trimmed, uppercased, and periods
   are converted to hyphens for Yahoo Finance notation; duplicates are removed.
2. Query Yahoo's US equity screener, restricted to the Nasdaq (`NMS`) and NYSE
   (`NYQ`) exchanges.
3. Request screener results in pages of up to 250, sorted by ticker. The script
   checks each page against the requested symbols and stops when all are found
   or the screener has no more pages. A short pause separates page requests;
   the scan is capped at 100 pages.
4. Format the matching quote fields and append a snapshot to a 10-second CSV
   and, when due, its paired 1-minute CSV in `backend/data/yfinance/`.

The CSV columns are `DateTime`, `Symbol`, `Name`, `Price`, `Change`, `Change %`,
`Volume`, `Avg Vol (3M)`, `Market Cap`, `P/E Ratio (TTM)`, `52 Wk Change %`, and
`52 Wk Lo`, and `52 Wk High`. `DateTime` is written first in the format
`YYYY-MM-DD HH:MM:SS.ffffff`, using `America/New_York` time (EST or EDT).
It comes from each quote's Yahoo `regularMarketTime`, converted from its Unix
timestamp. The fetch time is still reported in the terminal. Outside regular
hours, `regularMarketTime` may refer to the last regular-session quote rather
than the fetch time.

## Run it

```bash
source .venv/bin/activate
python backend/scripts/fetch_yfinance_stock_data.py
```

By default, the script stays running and fetches every 10 seconds regardless
of market hours. It creates a pair of timestamped files in `backend/data/yfinance/`:
`*_America_Top_Manufacturers_10sec.csv` receives every successful snapshot,
while `*_America_Top_Manufacturers_1min.csv` receives the first successful
snapshot and then the first successful snapshot in each new minute. Both files
have the same columns. `--once` writes one snapshot to both files and exits.
Stop the loop with `Ctrl+C`, or set a longer delay with `--interval 30`. The
interval is the wait after each completed refresh, so cycles never overlap.
Outside regular trading hours, Yahoo Finance may return the latest
regular-session quote rather than a new trade.
The dashboard's market-open charts read the newest matching timestamped pair
from `backend/data/yfinance/` through the local realtime API.

## Run tests

From the repository root, run:

```bash
.venv/bin/python -m unittest discover -s backend/tests -p 'test_*.py' -v
```

The tests verify that a successful snapshot goes to both output files on the
first fetch and that later 1-minute writes occur only when the minute changes.
Yahoo requests are mocked, so these tests do not verify live data retrieval.

For an opt-in one-minute live smoke test, run:

```bash
.venv/bin/python backend/tests/live_market_smoke.py
```

It runs the scraper's actual refresh loop for about one minute using a simulated
capture clock. It refreshes every 10 seconds and writes to a temporary CSV that
is removed at exit. The recorded times are simulated; the test does not modify
the production output files. It uses the network and can be rate-limited. An
in-progress Yahoo request can make the run last longer than one minute.

Use alternate input or output files when needed:

```bash
python backend/scripts/fetch_yfinance_stock_data.py \
  --tickers backend/config/filterTicker.json \
  --output data/stocks_10sec.csv
```

The input format is a JSON object with a `symbols` array of ticker strings.

## Optimization and tradeoffs

- **Batching:** Screener pages return up to 250 quote records per request. This
  avoids requesting each ticker separately, but the script may scan multiple
  pages because Yahoo's screener does not accept the watchlist as a direct
  symbol filter.
- **Early stop:** The scan ends as soon as every requested ticker is found.
  If a requested ticker is absent, it continues through available pages, up to
  the 100-page cap.
- **Universe limitation:** The screener query is limited to US Nasdaq and NYSE
  listings. Symbols on other exchanges, or symbols Yahoo does not return, are
  reported as missing.
- **Data quality:** Values come from Yahoo Finance screener data through
  `yfinance`; availability, timing, formatting, and field names may change.
  Missing quote fields are written as `--`.
- **Polling limits:** Each refresh may request multiple screener pages. A
  10-second interval can trigger Yahoo rate limits; increase the interval if
  refreshes begin failing.
- **Output scope:** Each refresh appends to the 10-second CSV. The first
  successful refresh and then one sample per minute are also appended to the
  paired 1-minute CSV. Headers are written when each file is new and checked
  before appending.
