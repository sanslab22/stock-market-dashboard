# Stock Market Dashboard

## Export Yahoo Finance quote data for a ticker watchlist

The backend script reads ticker symbols from `backend/config/filterTicker.json` and
uses yfinance's paginated equity screener to retrieve their quote and 52-week
data in batches. It appends each 10-second snapshot to a timestamped
`*_America_Top_Manufacturers_10sec.csv` file in `backend/data/yfinance/`, and appends the
first successful snapshot plus one sample per minute to a paired
`*_America_Top_Manufacturers_1min.csv` file. Both use the same CSV columns.
`DateTime` is Yahoo's `regularMarketTime` converted to Eastern Time; the fetch
time is reported in the terminal. Outside market hours, this may be the time of
the last regular-session quote. The script does not query tickers one by one.
The dashboard's “Change Since Market Open” and “1-Minute Change Since Open”
charts use the latest matching 10-second and 1-minute files from this pair.

For Mac users:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python backend/scripts/fetch_yfinance_stock_data.py
```

For Windows Users:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
python backend\scripts\fetch_yfinance_stock_data.py
```

The yfinance script stays running in the terminal, refreshing every 10 seconds
by default regardless of market hours. `--once` creates the paired files and
writes one snapshot to each before exiting. Yahoo Finance may return the latest
regular-session quote when the market is closed. Stop the continuous loop with
`Ctrl+C`; use `--interval 30` to wait 30 seconds between completed refreshes.
Because each refresh scans screener batches, frequent polling may be rate-limited
by Yahoo Finance.

Choose a different ticker file or output directory with `--tickers` and
`--output-dir`. Use `--output` to set the 10-second CSV path; the paired
1-minute file is created beside it with `_1min` appended:

```bash
python backend/scripts/fetch_yfinance_stock_data.py \
  --tickers backend/config/filterTicker.json \
  --output-dir data/manufacturer-runs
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

The TypeScript frontend lives in `frontend/`. The provider tabs select
yfinance, Alpaca, or Finhub for both charts. Each provider writes timestamped
10-second and 1-minute CSVs under its own folder:
`backend/data/yfinance/`, `backend/data/alpaca/`, and `backend/data/finnhub/`.
The Alpaca and Finhub CSVs contain `DateTime,Symbol,Open`; the API normalizes
yfinance's `Price` field to the same chart-facing `open` value. The portfolio
panel is a placeholder.

Start the backend API and frontend together from the repository root:

```bash
./start_dashboard.sh
```

The backend API automatically starts the yfinance, Alpaca, and Finnhub data
streams. Set `ALPACA_API_KEY`, `ALPACA_API_SECRET`, and `FINHUB_API_KEY` in a
root `.env` file before starting the dashboard. The Alpaca and Finnhub streams
use `backend/config/filterTicker.json`; Alpaca's free IEX feed may reject a
watchlist larger than its account limit. Press `Ctrl+C` to stop the backend
(including its streams) and frontend.
By default, the charts only plot regular-session samples. To include
out-of-session samples, using the first available snapshot as the baseline when
there are no regular-session samples, run:

```bash
./start_dashboard.sh --include-outside-session
```

Yahoo Finance may return unchanged regular-session prices outside market hours,
so the resulting chart can be flat.

On Windows PowerShell, run:

```powershell
.\start_dashboard.ps1
```

To include out-of-session samples in the charts, run:

```powershell
.\start_dashboard.ps1 -IncludeOutsideSession
```

For a 10-minute local run using generated yfinance, Alpaca, and Finhub CSVs:

```bash
./start_mock_dashboard.sh
```

On Windows, use `.\start_mock_dashboard.ps1`. The mock dashboard reads and
appends generated snapshots to the six provider CSVs in `backend/mock-data/`.
It clears those six CSVs back to their headers at startup and preserves
`filterTicker.json`; no live provider credentials are needed.

Run the local API and all three provider streams directly from the repository root:

```bash
.venv/bin/python backend/scripts/realtime_api.py
```

Then start the frontend in another terminal:

```bash
npm --prefix frontend install
npm --prefix frontend run dev
```

The API binds to `127.0.0.1:8010`; Vite proxies the frontend's `/api` requests
to it. New CSV snapshots appear on the charts on the next poll.

## Optional legacy mock-data streamer

To append the prepared mock snapshots to the legacy realtime CSVs, run this
from the repository root in another terminal:

```bash
.venv/bin/python backend/scripts/stream_mock_data.py
```

The current dashboard charts do not use these mock CSVs. The streamer resumes
after complete snapshots already in the realtime CSV. It
continues appending the 14 fast-mover rows together from ANT through JPM every
10 seconds by default, and appends one timestamp group from the one-minute mock
data to `backend/data/2026-12-5-1min_RealTime.csv` at the same rate. Source
files live in `backend/mock-data/`. Stop it sooner with `Ctrl+C`. For quicker
tests, pass `--interval 1`.

## Detailed scraping guides

- [yfinance screener method](backend/docs/yfinance-screener.md)
- [Yahoo Finance page scraper](backend/docs/yahoo-page-scraper.md)

## Run tests

Run the backend tests from the repository root with:

```bash
.venv/bin/python -m unittest discover -s backend/tests -p 'test_*.py' -v
```

The scraper tests mock Yahoo requests, so they do not retrieve live market data.

To opt in to a one-minute live smoke test, run:

```bash
.venv/bin/python backend/tests/live_market_smoke.py
```

This test runs the scraper's actual refresh loop for about one minute with a
simulated capture clock. It refreshes every 10 seconds and writes paired CSVs
only to a temporary directory that is removed when the test ends. It makes real
network requests and may be rate-limited by Yahoo Finance; an in-progress
request can make the run last longer than one minute.

The Python backend is isolated in `backend/`, separate from `frontend/`.

Backend files are grouped by purpose: executable Python modules are in
`backend/scripts/`, ticker configuration in `backend/config/`, source fixtures
in `backend/mock-data/`, generated CSVs in `backend/data/`, and tests and guides
in `backend/tests/` and `backend/docs/`.