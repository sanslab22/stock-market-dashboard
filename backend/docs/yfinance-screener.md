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
4. Format the matching quote fields, add one Eastern Time capture timestamp,
   and append the snapshot to `backend/data/52_week_high.csv`.

The CSV columns are `DateTime`, `Symbol`, `Name`, `Price`, `Change`, `Change %`,
`Volume`, `Avg Vol (3M)`, `Market Cap`, `P/E Ratio (TTM)`, `52 Wk Change %`, and
`52 Wk Lo`, and `52 Wk High`. `DateTime` is written first in the format
`YYYY-MM-DD HH:MM:SS.ffffff`, using `America/New_York` time (EST or EDT).

## Run it

```bash
source .venv/bin/activate
python backend/scripts/scrape_52_week_high.py
```

By default, the script stays running in the terminal and refreshes every 10
seconds during weekdays from 9:30 a.m. to 4:00 p.m. ET. Outside those hours it
waits until the next weekday open; `--once` follows the same schedule. If a
multi-page fetch reaches 4:00 p.m., that incomplete snapshot is discarded.
Each completed snapshot is appended to the CSV. Stop it with `Ctrl+C`, or set
a longer delay with `--interval 30`. The interval is the wait after each
completed refresh, so cycles never overlap. The CSV grows over time.

The schedule uses weekdays and regular hours only; it does not skip US market
holidays or account for early closes.

## Test market-hours behavior

From the repository root, run:

```bash
.venv/bin/python -m unittest discover -s backend/tests -p 'test_*.py' -v
```

The tests cover Eastern Time session boundaries, waiting for the next weekday
open, preventing requests after close, and discarding a snapshot that finishes
at close. The clock and Yahoo requests are mocked, so these tests do not verify
live data retrieval.

For an opt-in one-minute live smoke test, run:

```bash
.venv/bin/python backend/tests/live_market_smoke.py
```

It runs the scraper's actual refresh loop for about one minute using a simulated
weekday market clock. It refreshes every 10 seconds and writes to a temporary
CSV that is removed at exit. The recorded times are simulated; the test does
not modify `backend/data/52_week_high.csv`. It uses the network and can be rate-limited. An
in-progress Yahoo request can make the run last longer than one minute.

Use alternate input or output files when needed:

```bash
python backend/scripts/scrape_52_week_high.py \
  --tickers data/filterTicker.json \
  --output data/52_week_high.csv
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
- **Output scope:** Each refresh appends to the selected output CSV. The header
  is written only when the file is new; existing headers are checked before
  appending. The default is `backend/data/52_week_high.csv`.
