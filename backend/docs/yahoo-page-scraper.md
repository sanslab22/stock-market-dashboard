# Yahoo Finance Page Scraper

This method uses Playwright with Chromium to read Yahoo Finance's public
52-week-gainers table at
`https://finance.yahoo.com/markets/stocks/52-week-gainers/`. It filters rows
against the symbols in `backend/config/filterTicker.json`.

## Retrieval flow

1. Open the gainers page in a headless Chromium browser and check for an HTTP
   error.
2. Find the table using the supplied CSS selector. If the selector no longer
   resolves, look for a table with the expected gainers headers.
3. Read the current page's headers and rows. Empty-header columns (such as the
   chart icon column) are omitted from the CSV.
4. Normalize each row's symbol and keep only requested symbols. Duplicate rows
   are discarded.
5. If requested symbols are still missing, advance through the table's
   pagination. The scraper stops when it finds every requested symbol or
   reaches the final page. It has a 100-page safety limit.
6. Add a local capture timestamp and write `yahoo_52_week_gainers.csv`.

Pagination is performed through the page's next-page control; the script does
not open a separate quote page for each ticker. It waits for the table content
to change after advancing, and the control click accounts for Yahoo's
re-rendering pagination UI.

The CSV begins with `DateTime`, followed by the table's non-empty headers, such
as `Symbol`, `Name`, `Price`, `Change`, `Change %`, `Volume`, `Avg Vol (3M)`,
`Market Cap`, `P/E Ratio (TTM)`, `52 Wk Change %`, `52 Wk Lo`, and
`52 Wk High`. The timestamp uses local time in
`YYYY-MM-DD HH:MM:SS.ffffff` format.

## Run it

Install the requirements and Chromium if not already available:

```bash
python -m pip install -r backend/requirements.txt
python -m playwright install chromium
python backend/scripts/scrape_yahoo_52_week_gainers.py
```

Use alternate input or output files when needed:

```bash
python backend/scripts/scrape_yahoo_52_week_gainers.py \
  --tickers backend/config/filterTicker.json \
  --output data/yahoo_gainers.csv
```

The input format is a JSON object with a `symbols` array of ticker strings.

## Optimization and tradeoffs

- **One screener traversal:** The script reads the shared gainers table and
  filters it locally rather than loading a quote page for every ticker. It
  stops paging early if all requested symbols have been found.
- **Partial matches:** A requested symbol appears in the output only if Yahoo
  includes it in the current 52-week-gainers table. Missing symbols are
  reported; this page cannot supply their quote data.
- **Pagination cost:** The table is paged, so one run can require many page
  transitions. The 100-page cap prevents an unexpectedly unbounded scan.
- **Page fragility:** CSS classes, table headers, and pagination controls can
  change. The header-based table fallback helps if the supplied selector
  changes, but structural changes may still require code updates.
- **Access and freshness:** Yahoo may change or restrict automated page access,
  and displayed values may be delayed. The scraper reports access failures; it
  does not attempt to bypass restrictions.
- **Output scope:** Each run replaces the selected output CSV. The default is
  `yahoo_52_week_gainers.csv`.
