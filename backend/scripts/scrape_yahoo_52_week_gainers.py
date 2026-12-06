"""Export Yahoo Finance's 52-week gainers table to CSV."""

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

from playwright.sync_api import (
    Locator,
    Page,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)

SOURCE_URL = "https://finance.yahoo.com/markets/stocks/52-week-gainers/"
TABLE_CONTAINER_SELECTOR = (
    "#main-content-wrapper > section.yf-7f9dbl > "
    "div.container.yf-1nql2a7 > div.tableContainer.yf-1nql2a7"
)
WAIT_TIMEOUT_MS = 30_000
MAX_PAGES = 100
REQUIRED_HEADERS = {"symbol", "name", "52 wk change %", "52 wk range"}
BACKEND_DIR = Path(__file__).resolve().parents[1]
TICKER_CONFIG = BACKEND_DIR / "config" / "filterTicker.json"
DEFAULT_OUTPUT = BACKEND_DIR / "data" / "yahoo_52_week_gainers.csv"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export Yahoo Finance's 52-week gainers table as CSV."
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="CSV output path",
    )
    parser.add_argument(
        "-t",
        "--tickers",
        type=Path,
        default=TICKER_CONFIG,
        help="JSON file containing a symbols array",
    )
    return parser.parse_args()


def normalize_symbol(symbol: str) -> str:
    return symbol.strip().upper().replace(".", "-")


def load_symbols(path: Path) -> set[str]:
    try:
        with path.open(encoding="utf-8") as json_file:
            data = json.load(json_file)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{path} is not valid JSON: {exc}") from exc

    if not isinstance(data, dict) or not isinstance(data.get("symbols"), list):
        raise RuntimeError(f"{path} must contain a JSON array named 'symbols'.")

    symbols: set[str] = set()
    for value in data["symbols"]:
        if not isinstance(value, str) or not normalize_symbol(value):
            raise RuntimeError("Every entry in 'symbols' must be a non-empty string.")
        symbols.add(normalize_symbol(value))

    if not symbols:
        raise RuntimeError(f"{path} contains no ticker symbols.")
    return symbols


def find_table(page: Page) -> Locator:
    table = page.locator(TABLE_CONTAINER_SELECTOR).locator("table").first
    try:
        table.wait_for(state="visible", timeout=WAIT_TIMEOUT_MS)
        return table
    except PlaywrightTimeoutError:
        for candidate in page.locator("table").all():
            headers = {
                " ".join(text.split()).lower()
                for text in candidate.locator("thead th").all_inner_texts()
            }
            if REQUIRED_HEADERS.issubset(headers):
                return candidate
    raise RuntimeError("Could not find Yahoo Finance's 52-week gainers table.")


def read_current_page(table: Locator) -> tuple[list[str], list[list[str]]]:
    raw_headers = [
        " ".join(text.split())
        for text in table.locator("thead th").all_inner_texts()
    ]
    kept_indexes = [index for index, header in enumerate(raw_headers) if header]
    headers = [raw_headers[index] for index in kept_indexes]
    if not headers:
        raise RuntimeError("The gainers table did not contain column headers.")

    rows: list[list[str]] = []
    for row_index, row in enumerate(table.locator("tbody tr").all()):
        cells = [" ".join(text.split()) for text in row.locator("td").all_inner_texts()]
        if cells:
            if len(cells) != len(raw_headers):
                raise RuntimeError(
                    f"Table row {row_index + 1} has {len(cells)} cells, "
                    f"but the header has {len(raw_headers)} columns."
                )
            rows.append([cells[index] for index in kept_indexes])

    range_index = next(
        (
            index
            for index, header in enumerate(headers)
            if header.lower() == "52 wk range"
        ),
        None,
    )
    if range_index is None:
        raise RuntimeError("The gainers table did not contain a 52 Wk Range column.")

    expanded_headers = [
        *headers[:range_index],
        "52 Wk Lo",
        "52 Wk High",
        *headers[range_index + 1 :],
    ]
    expanded_rows: list[list[str]] = []
    for row_index, row in enumerate(rows):
        range_values = row[range_index].replace(" - ", " ").split()
        if not range_values or range_values == ["--"]:
            low, high = "--", "--"
        elif len(range_values) == 2:
            low, high = range_values
        else:
            raise RuntimeError(
                f"Table row {row_index + 1} has an invalid 52 Wk Range value."
            )
        expanded_rows.append(
            [*row[:range_index], low, high, *row[range_index + 1 :]]
        )
    return expanded_headers, expanded_rows


def scrape_table(
    requested_symbols: set[str],
) -> tuple[list[str], list[list[str]], int, set[str]]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            response = page.goto(
                SOURCE_URL,
                wait_until="domcontentloaded",
                timeout=WAIT_TIMEOUT_MS,
            )
            if response is not None and response.status >= 400:
                raise RuntimeError(f"Yahoo Finance returned HTTP {response.status}.")

            table = find_table(page)
            all_rows: list[list[str]] = []
            seen_rows: set[tuple[str, ...]] = set()
            found_symbols: set[str] = set()
            page_count = 0

            while True:
                page_count += 1
                headers, rows = read_current_page(table)
                normalized_headers = [" ".join(header.split()).lower() for header in headers]
                if "symbol" not in normalized_headers:
                    raise RuntimeError("The gainers table did not contain a Symbol column.")
                symbol_index = normalized_headers.index("symbol")

                for row in rows:
                    symbol = normalize_symbol(row[symbol_index])
                    if symbol not in requested_symbols:
                        continue
                    row_key = tuple(row)
                    if row_key not in seen_rows:
                        seen_rows.add(row_key)
                        all_rows.append(row)
                    found_symbols.add(symbol)

                if found_symbols == requested_symbols:
                    break

                next_page = page.get_by_role(
                    "button", name="Goto next page", exact=True
                )
                if not next_page.count() or next_page.is_disabled():
                    break
                if page_count >= MAX_PAGES:
                    raise RuntimeError(
                        f"Reached the {MAX_PAGES}-page safety limit while more "
                        "results were available."
                    )

                previous_table_text = table.inner_text()
                # Yahoo re-renders the animated pagination control during transitions.
                next_page.click(force=True)
                page.wait_for_function(
                    """({selector, previous}) => {
                        const current = document.querySelector(selector)
                            ?.querySelector("table");
                        return current && current.innerText !== previous;
                    }""",
                    arg={
                        "selector": TABLE_CONTAINER_SELECTOR,
                        "previous": previous_table_text,
                    },
                    timeout=WAIT_TIMEOUT_MS,
                )

            if not all_rows:
                headers, _ = read_current_page(table)
            return headers, all_rows, page_count, requested_symbols - found_symbols
        finally:
            browser.close()


def write_csv(
    output: Path,
    headers: list[str],
    rows: list[list[str]],
    captured_at: str,
) -> None:
    with output.open("w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(["DateTime", *headers])
        writer.writerows([captured_at, *row] for row in rows)


def main() -> int:
    args = parse_args()
    try:
        requested_symbols = load_symbols(args.tickers)
        headers, rows, page_count, missing_symbols = scrape_table(requested_symbols)
        captured_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")
        write_csv(args.output, headers, rows, captured_at)
    except (OSError, PlaywrightTimeoutError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(
        f"Saved {len(rows)} of {len(requested_symbols)} requested tickers "
        f"from {page_count} pages to {args.output} (captured {captured_at})"
    )
    if missing_symbols:
        print(
            "No matching 52-week-gainers rows found for: "
            + ", ".join(sorted(missing_symbols)),
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
