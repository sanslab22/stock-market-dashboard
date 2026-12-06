"""Export Yahoo Finance screener data for a JSON ticker watchlist."""

import argparse
import csv
import json
import sys
import time
from datetime import datetime, time as datetime_time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yfinance as yf
from yfinance import EquityQuery
from yfinance.exceptions import YFException

PAGE_SIZE = 250
MAX_PAGES = 100
BACKEND_DIR = Path(__file__).resolve().parents[1]
TICKER_CONFIG = BACKEND_DIR / "config" / "filterTicker.json"
DEFAULT_OUTPUT = BACKEND_DIR / "data" / "52_week_high.csv"
EASTERN = ZoneInfo("America/New_York")
SESSION_OPEN = datetime_time(9, 30)
SESSION_CLOSE = datetime_time(16, 0)
CSV_FIELDS = [
    "DateTime",
    "Symbol",
    "Name",
    "Price",
    "Change",
    "Change %",
    "Volume",
    "Avg Vol (3M)",
    "Market Cap",
    "P/E Ratio (TTM)",
    "52 Wk Change %",
    "52 Wk Lo",
    "52 Wk High",
]


def pause(seconds: float) -> None:
    time.sleep(seconds)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch Yahoo Finance screener data for JSON ticker symbols."
    )
    parser.add_argument(
        "-t",
        "--tickers",
        type=Path,
        default=TICKER_CONFIG,
        help="JSON file containing a symbols array",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="CSV output path",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=10,
        help="Seconds to wait after each refresh (minimum 10, default: 10)",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Fetch once instead of continuing to refresh",
    )
    args = parser.parse_args()
    if args.interval < 10:
        parser.error("--interval must be at least 10 seconds.")
    return args


def normalize_symbol(symbol: str) -> str:
    return symbol.strip().upper().replace(".", "-")


def is_market_open(now: datetime) -> bool:
    local_now = now.astimezone(EASTERN)
    return (
        local_now.weekday() < 5
        and SESSION_OPEN <= local_now.time() < SESSION_CLOSE
    )


def next_market_open(now: datetime) -> datetime:
    local_now = now.astimezone(EASTERN)
    next_date = local_now.date()
    if local_now.weekday() < 5 and local_now.time() < SESSION_OPEN:
        return datetime.combine(next_date, SESSION_OPEN, tzinfo=EASTERN)

    next_date += timedelta(days=1)
    while next_date.weekday() >= 5:
        next_date += timedelta(days=1)
    return datetime.combine(next_date, SESSION_OPEN, tzinfo=EASTERN)


def wait_until_market_open() -> None:
    now = datetime.now(EASTERN)
    if is_market_open(now):
        return

    opening = next_market_open(now)
    wait_seconds = max(0, (opening - now).total_seconds())
    print(
        f"Outside market hours; waiting until {opening:%Y-%m-%d %H:%M:%S} ET.",
        flush=True,
    )
    time.sleep(wait_seconds)


def load_symbols(path: Path) -> dict[str, str]:
    try:
        with path.open(encoding="utf-8") as json_file:
            data = json.load(json_file)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{path} is not valid JSON: {exc}") from exc

    if not isinstance(data, dict) or not isinstance(data.get("symbols"), list):
        raise RuntimeError(f"{path} must contain a JSON array named 'symbols'.")

    symbols: dict[str, str] = {}
    for value in data["symbols"]:
        if not isinstance(value, str) or not normalize_symbol(value):
            raise RuntimeError("Every entry in 'symbols' must be a non-empty string.")
        symbols.setdefault(normalize_symbol(value), value.strip().upper())

    if not symbols:
        raise RuntimeError(f"{path} contains no ticker symbols.")
    return symbols


def fetch_quotes(
    requested_symbols: set[str], market_close: datetime
) -> tuple[dict[str, dict[str, object]], int, set[str]]:
    query = EquityQuery("and", [
        EquityQuery("eq", ["region", "us"]),
        EquityQuery("is-in", ["exchange", "NMS", "NYQ"]),
    ])
    quotes_by_symbol: dict[str, dict[str, object]] = {}
    offset = 0
    page_count = 0
    total = 0

    while page_count < MAX_PAGES:
        if datetime.now(EASTERN) >= market_close:
            raise RuntimeError("Market closed before the screener scan completed.")
        result = yf.screen(
            query,
            offset=offset,
            size=PAGE_SIZE,
            sortField="ticker",
            sortAsc=True,
        )
        quotes = result.get("quotes", [])
        if not isinstance(quotes, list):
            raise RuntimeError("Yahoo Finance returned an invalid screener response.")

        page_count += 1
        total = int(result.get("total", 0))
        for quote in quotes:
            symbol = quote.get("symbol")
            if isinstance(symbol, str):
                normalized = normalize_symbol(symbol)
                if normalized in requested_symbols:
                    quotes_by_symbol[normalized] = quote

        if requested_symbols.issubset(quotes_by_symbol):
            break
        if not quotes or offset + len(quotes) >= total:
            break

        offset += len(quotes)
        pause(0.1)

    if page_count >= MAX_PAGES and not requested_symbols.issubset(quotes_by_symbol):
        raise RuntimeError(
            f"Stopped after the {MAX_PAGES}-page safety limit; some tickers "
            "may not have been reached."
        )

    return quotes_by_symbol, page_count, requested_symbols - quotes_by_symbol.keys()


def format_decimal(value: object, *, signed: bool = False, suffix: str = "") -> str:
    if not isinstance(value, (int, float)):
        return "--"
    sign = "+" if signed else ""
    return f"{value:{sign}.2f}{suffix}"


def format_compact_number(value: object) -> str:
    if not isinstance(value, (int, float)):
        return "--"
    number = float(value)
    for divisor, suffix in (
        (1_000_000_000_000, "T"),
        (1_000_000_000, "B"),
        (1_000_000, "M"),
        (1_000, "K"),
    ):
        if abs(number) >= divisor:
            return f"{number / divisor:.3f}{suffix}"
    return f"{int(number):,}"


def rows_for_symbols(
    symbols: dict[str, str], quotes: dict[str, dict[str, object]], captured_at: str
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for yahoo_symbol, requested_symbol in symbols.items():
        quote = quotes.get(yahoo_symbol)
        if quote is None:
            continue
        rows.append(
            {
                "DateTime": captured_at,
                "Symbol": requested_symbol,
                "Name": str(quote.get("shortName") or quote.get("longName") or "--"),
                "Price": format_decimal(quote.get("regularMarketPrice")),
                "Change": format_decimal(
                    quote.get("regularMarketChange"), signed=True
                ),
                "Change %": format_decimal(
                    quote.get("regularMarketChangePercent"),
                    signed=True,
                    suffix="%",
                ),
                "Volume": format_compact_number(quote.get("regularMarketVolume")),
                "Avg Vol (3M)": format_compact_number(
                    quote.get("averageDailyVolume3Month")
                ),
                "Market Cap": format_compact_number(quote.get("marketCap")),
                "P/E Ratio (TTM)": format_decimal(quote.get("trailingPE")),
                "52 Wk Change %": format_decimal(
                    quote.get("fiftyTwoWeekChangePercent"),
                    signed=True,
                    suffix="%",
                ),
                "52 Wk Lo": format_decimal(quote.get("fiftyTwoWeekLow")),
                "52 Wk High": format_decimal(quote.get("fiftyTwoWeekHigh")),
            }
        )
    return rows


def write_csv(output: Path, rows: list[dict[str, str]]) -> None:
    has_existing_rows = output.exists() and output.stat().st_size > 0
    if has_existing_rows:
        with output.open("r", newline="", encoding="utf-8-sig") as csv_file:
            existing_fields = next(csv.reader(csv_file), [])
        if existing_fields != CSV_FIELDS:
            raise RuntimeError(
                f"Cannot append to {output}: its columns do not match this script."
            )

    mode = "a" if has_existing_rows else "w"
    encoding = "utf-8" if has_existing_rows else "utf-8-sig"
    with output.open(mode, newline="", encoding=encoding) as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_FIELDS)
        if not has_existing_rows:
            writer.writeheader()
        writer.writerows(rows)


def update_csv(symbols: dict[str, str], output: Path) -> None:
    started_at = datetime.now(EASTERN)
    if not is_market_open(started_at):
        raise RuntimeError("The market is closed; no data was captured.")
    market_close = datetime.combine(started_at.date(), SESSION_CLOSE, tzinfo=EASTERN)
    quotes, page_count, missing = fetch_quotes(set(symbols), market_close)
    capture_time = datetime.now(EASTERN)
    if capture_time >= market_close:
        raise RuntimeError("Market closed before the snapshot could be appended.")
    captured_at = capture_time.strftime("%Y-%m-%d %H:%M:%S.%f")
    rows = rows_for_symbols(symbols, quotes, captured_at)
    if not rows:
        raise RuntimeError("Yahoo Finance returned no quotes for the listed tickers.")
    write_csv(output, rows)

    print(
        f"Saved data for {len(rows)} of {len(symbols)} tickers from "
        f"{page_count} screener pages to {output} (captured {captured_at})",
        flush=True,
    )
    if missing:
        print(
            "No Yahoo Finance screener data for: " + ", ".join(sorted(missing)),
            file=sys.stderr,
            flush=True,
        )


def main() -> int:
    args = parse_args()
    try:
        symbols = load_symbols(args.tickers)
    except (OSError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    try:
        if args.once:
            wait_until_market_open()
            update_csv(symbols, args.output)
            return 0

        print(
            f"Refreshing every {args.interval:g} seconds during weekday market "
            "hours (9:30 a.m.–4:00 p.m. ET); press Ctrl+C to stop. "
            "Each refresh appends to the output CSV.",
            flush=True,
        )
        while True:
            wait_until_market_open()
            try:
                update_csv(symbols, args.output)
            except (OSError, RuntimeError, YFException) as exc:
                print(f"Refresh failed; will retry: {exc}", file=sys.stderr, flush=True)
            pause(args.interval)
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr, flush=True)
    except (OSError, RuntimeError, YFException) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
