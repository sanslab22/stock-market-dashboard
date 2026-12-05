# Stock Market Dashboard

## Export 52-week-high stocks to CSV

The scraper uses Playwright to wait for the stock table to render, then saves
the rows currently loaded on Investing.com to `52_week_high.csv`. It tries the
provided CSS selector first and falls back to matching the table's column
headers if the page layout has changed.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium
python scrape_52_week_high.py
```

Choose a different output path with `--output`:

```bash
python scrape_52_week_high.py --output data/stocks.csv
```

The script exports the loaded table rows; it does not navigate through
additional pages. Investing.com can change its page structure and headers, so
the selector or header matching may need updating if the script times out. Use
the site in accordance with its terms and avoid frequent automated requests.