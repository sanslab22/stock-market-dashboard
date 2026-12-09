"""Fetch Yahoo Finance stock data for a JSON ticker watchlist."""

import argparse
import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import logging

import yfinance as yf
from yfinance import EquityQuery
from yfinance.exceptions import YFException

PAGE_SIZE = 250
MAX_PAGES = 100
BACKEND_DIR = Path(__file__).resolve().parents[1]
TICKER_CONFIG = BACKEND_DIR / "config" / "filterTicker.json"
DEFAULT_OUTPUT_DIR = BACKEND_DIR / "data" / "yfinance"
EASTERN = ZoneInfo("America/New_York")
logger = logging.getLogger("yfinance_collector")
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
    output_group = parser.add_mutually_exclusive_group()
    output_group.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for timestamped output CSVs",
    )
    output_group.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Override the 10-second CSV path; its 1-minute companion is created beside it",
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


def get_output_paths(
    session_started_at: datetime,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    output: Path | None = None,
) -> tuple[Path, Path]:
    if output is not None:
        suffix = output.suffix or ".csv"
        minute_output = output.with_name(f"{output.stem}_1min{suffix}")
        return output, minute_output

    timestamp = session_started_at.strftime("%Y-%m-%d_%H-%M-%S_%f")
    ten_second_output = (
        output_dir / f"{timestamp}_10sec.csv"
    )
    one_minute_output = (
        output_dir / f"{timestamp}_1min.csv"
    )
    return ten_second_output, one_minute_output


def fetch_quotes(
    requested_symbols: set[str],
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


def format_market_datetime(value: object, symbol: str) -> str:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise RuntimeError(
            f"Yahoo Finance did not provide a valid regularMarketTime for {symbol}."
        )
    try:
        published_at = datetime.fromtimestamp(value, tz=EASTERN)
    except (OverflowError, OSError, ValueError) as error:
        raise RuntimeError(
            f"Yahoo Finance provided an invalid regularMarketTime for {symbol}."
        ) from error
    return published_at.strftime("%Y-%m-%d %H:%M:%S.%f")


def rows_for_symbols(
    symbols: dict[str, str], quotes: dict[str, dict[str, object]]
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for yahoo_symbol, requested_symbol in symbols.items():
        quote = quotes.get(yahoo_symbol)
        if quote is None:
            continue
        rows.append(
            {
                "DateTime": format_market_datetime(
                    quote.get("regularMarketTime"),
                    requested_symbol,
                ),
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
    output.parent.mkdir(parents=True, exist_ok=True)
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


def update_csv(
    symbols: dict[str, str],
    ten_second_output: Path,
    one_minute_output: Path,
    last_minute_bucket: str | None,
) -> str:
    quotes, page_count, missing = fetch_quotes(set(symbols))
    capture_time = datetime.now(EASTERN)
    captured_at = capture_time.strftime("%Y-%m-%d %H:%M:%S.%f")
    rows = rows_for_symbols(symbols, quotes)
    if not rows:
        raise RuntimeError("Yahoo Finance returned no quotes for the listed tickers.")
    write_csv(ten_second_output, rows)
    logger.info(
        "Saved %s ticker snapshots to %s.",
        len(rows),
        ten_second_output,
    )

    minute_bucket = capture_time.strftime("%Y-%m-%d %H:%M %z")
    if last_minute_bucket is None or minute_bucket > last_minute_bucket:
        write_csv(one_minute_output, rows)
        logger.info(
            "Saved %s ticker snapshots to %s.",
            len(rows),
            one_minute_output,
        )
        print(
            f"Included snapshot in the 1-minute file {one_minute_output}.",
            flush=True,
        )
        last_minute_bucket = minute_bucket

    print(
        f"Saved data for {len(rows)} of {len(symbols)} tickers from "
        f"{page_count} screener pages to {ten_second_output} "
        f"(fetched {captured_at})",
        flush=True,
    )
    
    if missing:
        missing_symbols = ", ".join(sorted(missing))
        print(
            "No Yahoo Finance screener data for: " + missing_symbols,
            file=sys.stderr,
            flush=True,
        )
        logger.warning(
            "No Yahoo Finance screener data for: %s",
            missing_symbols,
        )

    return last_minute_bucket

def setup_logging(log_dir: Path) -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)

    log_file = log_dir / "yfinance.log"

    logging.basicConfig(
        filename=log_file,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s: %(message)s",
        encoding="utf-8",
        force=True,
    )

    return logging.getLogger("yfinance_collector")

def main() -> int:
    args = parse_args()
    log_dir = (
        args.output.parent
        if args.output is not None
        else args.output_dir
    )

    logger = setup_logging(log_dir)

    logger.info("Starting Yahoo Finance data collector.")
    logger.info("Ticker configuration: %s", args.tickers)
    logger.info("Output directory: %s", log_dir)
    logger.info("Refresh interval: %s seconds", args.interval)
    
    try:
        symbols = load_symbols(args.tickers)
        logger.info(
            "Loaded %s ticker symbols: %s",
            len(symbols),
            list(symbols.values()),
        )
    except (OSError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    try:
        session_started_at = datetime.now(EASTERN)
        ten_second_output, one_minute_output = get_output_paths(
            session_started_at,
            args.output_dir,
            args.output,
        )
        last_minute_bucket = None
        if args.once:
            update_csv(
                symbols,
                ten_second_output,
                one_minute_output,
                last_minute_bucket,
            )
            return 0

        print(
            f"Refreshing every {args.interval:g} seconds; press Ctrl+C to stop. "
            f"Appending 1-minute snapshots to {one_minute_output}.",
            flush=True,
        )
        while True:
            try:
                last_minute_bucket = update_csv(
                    symbols,
                    ten_second_output,
                    one_minute_output,
                    last_minute_bucket,
                )
            except (OSError, RuntimeError, YFException) as exc:
                print(f"Refresh failed; will retry: {exc}", file=sys.stderr, flush=True)
            pause(args.interval)
    except KeyboardInterrupt:
        logger.info("Yahoo Finance collector stopped by user.")
        print("\nStopped.", file=sys.stderr, flush=True)
    except (OSError, RuntimeError, YFException) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
