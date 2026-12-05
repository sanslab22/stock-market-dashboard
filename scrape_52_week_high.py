"""Export the currently displayed Investing.com 52-week-high table to CSV."""

import argparse
import csv
import sys
from pathlib import Path

from playwright.sync_api import (
    Locator,
    Page,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)

SOURCE_URL = "https://www.investing.com/equities/52-week-high"
TABLE_CONTAINER_SELECTOR = r"""#__next > div.md\:relative.md\:bg-white > div.relative.flex > div.grid.flex-1.grid-cols-1.px-4.pt-6.font-sans-v2.text-\[\#232526\].antialiased.transition-all.xl\:container.sm\:px-6.sm\:pt-8.md\:gap-6.md\:px-7.md\:pt-10.md2\:gap-8.md2\:px-8.xl\:gap-10.xl\:px-10.xxlMax\:mx-auto.md\:grid-cols-\[1fr_72px\].md2\:grid-cols-\[1fr_420px\] > div.min-w-0 > div:nth-child(4) > div.relative.w-full"""
WAIT_TIMEOUT_MS = 30_000
TABLE_HEADERS = {"name", "last", "high", "low", "chg. %", "vol.", "upside", "time"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Save the currently displayed 52-week-high stock table as CSV."
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("52_week_high.csv"),
        help="CSV output path (default: 52_week_high.csv)",
    )
    return parser.parse_args()


def find_stock_table(page: Page) -> Locator:
    container = page.locator(TABLE_CONTAINER_SELECTOR)
    if container.count():
        table = container.locator("table").first
        if table.count() and table.is_visible():
            return table

    page.get_by_role("columnheader", name="High", exact=True).wait_for(
        state="visible",
        timeout=WAIT_TIMEOUT_MS,
    )
    tables = page.locator("table")
    for index in range(tables.count()):
        table = tables.nth(index)
        if not table.is_visible():
            continue
        headers = {
            " ".join(text.split()).lower()
            for text in table.locator("thead th").all_inner_texts()
        }
        if TABLE_HEADERS.issubset(headers):
            return table
    raise RuntimeError("Could not find the 52-week-high stock table.")


def scrape_table() -> tuple[list[str], list[list[str]]]:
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
                raise RuntimeError(f"Investing.com returned HTTP {response.status}")

            table = find_stock_table(page)

            headers = [
                " ".join(text.split()) or f"column_{index + 1}"
                for index, text in enumerate(table.locator("thead th").all_inner_texts())
            ]
            if not headers:
                raise RuntimeError("The stock table did not contain column headers.")

            rows: list[list[str]] = []
            table_rows = table.locator("tbody tr")
            for row_index in range(table_rows.count()):
                cells = [
                    " ".join(text.split())
                    for text in table_rows.nth(row_index).locator("td").all_inner_texts()
                ]
                if cells:
                    if len(cells) != len(headers):
                        raise RuntimeError(
                            f"Table row {row_index + 1} has {len(cells)} cells, "
                            f"but the header has {len(headers)} columns."
                        )
                    rows.append(cells)

            if not rows:
                raise RuntimeError("The stock table loaded, but contained no data rows.")
            return headers, rows
        finally:
            browser.close()


def main() -> int:
    args = parse_args()
    try:
        headers, rows = scrape_table()
    except PlaywrightTimeoutError as exc:
        print(
            "Timed out waiting for the specified table. The page layout or selector "
            "may have changed.",
            file=sys.stderr,
        )
        print(str(exc), file=sys.stderr)
        return 1

    with args.output.open("w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(headers)
        writer.writerows(rows)

    print(f"Saved {len(rows)} rows to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
