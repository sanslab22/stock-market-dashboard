# Stock Market Dashboard

## Export Yahoo Finance quote data for a ticker watchlist

The backend script reads ticker symbols from `backend/config/filterTicker.json` and
uses yfinance's paginated equity screener to retrieve their quote and 52-week
data in batches. It writes the requested Yahoo Finance fields to
`backend/data/52_week_high.csv`, with Eastern Time capture time in the first
(`DateTime`) column; it does not query tickers one by one.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python -m playwright install chromium
python backend/scripts/scrape_52_week_high.py
```

The yfinance script stays running in the terminal, refreshing every 10 seconds
by default and appending each snapshot to `backend/data/52_week_high.csv` during
weekdays from 9:30 a.m. to 4:00 p.m. ET. It waits outside those hours, including
overnight and weekends; `--once` follows the same schedule. The schedule does
not account for US market holidays or early closes. Stop it with `Ctrl+C`; use
`--once` for one scheduled fetch or `--interval 30` to wait 30 seconds between
completed refreshes. Because each refresh scans screener batches, frequent
polling may be rate-limited by Yahoo Finance.

Choose different input and output paths with `--tickers` and `--output`:

```bash
python backend/scripts/scrape_52_week_high.py \
  --tickers backend/config/filterTicker.json \
  --output data/stocks.csv
```

## Alternative: scrape Yahoo Finance's 52-week gainers page

This script reads the table on Yahoo Finance's 52-week gainers page and follows
its pagination, up to 100 pages, during one run. It filters the table to the
symbols in `backend/config/filterTicker.json` and saves matching rows to
`backend/data/yahoo_52_week_gainers.csv`; it does not request each ticker separately.
Each row begins with a local capture date and time in the `DateTime` column.

```bash
python -m playwright install chromium
python backend/scripts/scrape_yahoo_52_week_gainers.py
```

The JSON file must contain a `symbols` array of ticker strings. Choose different
input or output paths with `--tickers` and `--output`:

```bash
python backend/scripts/scrape_yahoo_52_week_gainers.py \
  --tickers backend/config/filterTicker.json \
  --output data/yahoo_gainers.csv
```

Yahoo Finance can change its page structure or restrict automated requests.
Tickers absent from the current gainers screener are reported as unmatched. The
scraper reports access failures rather than trying to bypass access controls.

## React dashboard

The TypeScript frontend lives in `frontend/`. The first draft includes an
interactive ticker-performance chart with timeframe controls and hover details.
It reads ticker prices from `backend/data/fastestUpwardMoversRealTimeData.csv` and
refreshes the chart every two seconds. Chart 2 shows percentage change since
market open; Chart 3 plots one-minute close prices relative to the 9:30 open.
The portfolio panel is a placeholder.

Start the API, mock-data streamer, and frontend together from the repository
root:

```bash
./start_dashboard.sh
```

Press `Ctrl+C` to stop all three. To accelerate mock playback, run
`STREAM_INTERVAL=1 ./start_dashboard.sh`.

On Windows PowerShell, run:

```powershell
.\start_dashboard.ps1
```

For one-second mock playback, set `$env:STREAM_INTERVAL = "1"` before running
the script.

Run the local CSV API from the repository root in one terminal:

```bash
.venv/bin/python backend/scripts/realtime_api.py
```

Then start the frontend in another terminal:

```bash
npm --prefix frontend install
npm --prefix frontend run dev
```

The API binds only to `127.0.0.1:8000` and serves the fixed market data CSVs.
Vite proxies the frontend's `/api` requests to it. New CSV snapshots appear on
the charts on the next poll.

To append the prepared mock snapshots to the realtime CSV every 10 seconds,
run this from the repository root in another terminal:

```bash
.venv/bin/python backend/scripts/stream_mock_data.py
```

The streamer resumes after complete snapshots already in the realtime CSV. It
continues appending the 14 fast-mover rows together from ANT through JPM every
10 seconds by default, and appends one timestamp group from the one-minute mock
data to `backend/data/2026-12-5-1min_RealTime.csv` at the same rate. Source
files live in `backend/mock-data/`. Stop it sooner with `Ctrl+C`. For quicker
tests, pass `--interval 1`.

## Detailed scraping guides

- [yfinance screener method](backend/docs/yfinance-screener.md)
- [Yahoo Finance page scraper](backend/docs/yahoo-page-scraper.md)

## Run tests

Run the market-hours tests from the repository root with:

```bash
.venv/bin/python -m unittest discover -s backend/tests -p 'test_*.py' -v
```

These tests use a fixed clock and mocked Yahoo requests; they do not retrieve
live market data.

To opt in to a one-minute live smoke test, run:

```bash
.venv/bin/python backend/tests/live_market_smoke.py
```

This test runs the scraper's actual refresh loop for about one minute with a
simulated weekday market clock. It refreshes every 10 seconds and writes only
to a temporary CSV that is removed when the test ends. It makes real network
requests and may be rate-limited by Yahoo Finance; an in-progress request can
make the run last longer than one minute.

The Python backend is isolated in `backend/`, separate from `frontend/`.

Backend files are grouped by purpose: executable Python modules are in
`backend/scripts/`, ticker configuration in `backend/config/`, source fixtures
in `backend/mock-data/`, generated CSVs in `backend/data/`, and tests and guides
in `backend/tests/` and `backend/docs/`.