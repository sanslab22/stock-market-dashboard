"""Generate bounded mock snapshots for the supported provider CSVs."""

import argparse
import csv
import json
import math
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


BACKEND_DIR = Path(__file__).resolve().parents[1]
MOCK_DATA_DIR = BACKEND_DIR / "mock-data"
TICKER_FILE = MOCK_DATA_DIR / "filterTicker.json"
YFINANCE_FIELDS = [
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
TRADE_FIELDS = ["DateTime", "Symbol", "Open"]
ROBINHOOD_FIELDS = [
    "DateTime",
    "Symbol",
    "Price",
    "Bid",
    "Ask",
    "PreviousClose",
    "Change",
    "ChangePercent",
    "UpdatedAt",
]
EASTERN = ZoneInfo("America/New_York")
BASE_PRICES = (42.50, 127.25, 318.75, 96.20, 214.50, 73.80)


def price_at_sequence(base_price: float, ticker_index: int, sequence: int) -> float:
    generator = random.Random(47_000 + ticker_index)
    price = base_price
    for _ in range(sequence):
        price *= 1 + generator.gauss(0, 0.0012)
    return round(price, 2)


def load_tickers(path: Path = TICKER_FILE) -> list[tuple[str, str]]:
    with path.open(encoding="utf-8") as ticker_file:
        config = json.load(ticker_file)

    raw_symbols = config.get("symbols")
    names = config.get("names", {})
    if not isinstance(raw_symbols, list) or not isinstance(names, dict):
        raise ValueError(f"{path} must contain a 'symbols' array and 'names' object.")

    tickers = []
    seen_symbols = set()
    for symbol in raw_symbols:
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError(f"{path} contains an invalid ticker symbol.")
        symbol = symbol.strip().upper()
        if symbol in seen_symbols:
            continue
        name = names.get(symbol, symbol)
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"{path} has an invalid company name for {symbol}.")
        tickers.append((symbol, name.strip()))
        seen_symbols.add(symbol)

    if not tickers:
        raise ValueError(f"{path} contains no ticker symbols.")
    return tickers


def make_snapshot(
    tickers: list[tuple[str, str]], timestamp: datetime, sequence: int
) -> dict[str, list[dict[str, str]]]:
    yfinance_rows = []
    trade_rows = []
    robinhood_rows = []
    timestamp_et = timestamp.astimezone(EASTERN)
    timestamp_utc = timestamp_et.astimezone(timezone.utc).isoformat()
    yfinance_datetime = timestamp_et.strftime("%Y-%m-%d %H:%M:%S.%f")

    for index, (symbol, name) in enumerate(tickers):
        base_price = BASE_PRICES[index % len(BASE_PRICES)]
        price = price_at_sequence(base_price, index, sequence)
        previous_price = (
            base_price
            if sequence == 0
            else price_at_sequence(base_price, index, sequence - 1)
        )
        movement = round(price - base_price, 2)
        sample_change = round(price - previous_price, 2)
        change_percent = movement / base_price * 100
        yfinance_rows.append(
            {
                "DateTime": yfinance_datetime,
                "Symbol": symbol,
                "Name": name,
                "Price": f"{price:.2f}",
                "Change": f"{sample_change:+.2f}",
                "Change %": f"{change_percent:+.2f}%",
                "Volume": f"{100_000 + index * 1_000 + sequence * 100:,}",
                "Avg Vol (3M)": f"{500_000 + index * 5_000:,}",
                "Market Cap": f"{(base_price + 1) * 1_000_000_000:,}",
                "P/E Ratio (TTM)": f"{12 + index * 0.7:.2f}",
                "52 Wk Change %": f"{change_percent:+.2f}%",
                "52 Wk Lo": f"{base_price * 0.75:.2f}",
                "52 Wk High": f"{base_price * 1.25:.2f}",
            }
        )
        trade_rows.append(
            {
                "DateTime": timestamp_utc,
                "Symbol": symbol,
                "Open": f"{price:.2f}",
            }
        )
        robinhood_rows.append(
            {
                "DateTime": yfinance_datetime,
                "Symbol": symbol,
                "Price": f"{price:.2f}",
                "Bid": f"{max(price - 0.01, 0):.2f}",
                "Ask": f"{price + 0.01:.2f}",
                "PreviousClose": f"{base_price:.2f}",
                "Change": f"{movement:+.2f}",
                "ChangePercent": f"{change_percent:+.2f}",
                "UpdatedAt": timestamp_utc,
            }
        )

    return {
        "yfinance": yfinance_rows,
        "trades": trade_rows,
        "robinhood": robinhood_rows,
    }


def append_rows(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size:
        with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            existing_fields = next(csv.reader(csv_file), [])
        if existing_fields != fields:
            raise RuntimeError(f"Cannot append to {path}: columns do not match.")
        mode = "a"
        encoding = "utf-8"
    else:
        mode = "w"
        encoding = "utf-8-sig"

    with path.open(mode, encoding=encoding, newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fields)
        if mode == "w":
            writer.writeheader()
        writer.writerows(rows)


def reset_mock_files(output_dir: Path) -> None:
    file_fields = {
        "mock-yfinance-data.csv": YFINANCE_FIELDS,
        "mock-yfinance-data-1min.csv": YFINANCE_FIELDS,
        "mock-alpaca-data.csv": TRADE_FIELDS,
        "mock-alpaca-data-1min.csv": TRADE_FIELDS,
        "mock-finhub-data.csv": TRADE_FIELDS,
        "mock-finhub-data-1min.csv": TRADE_FIELDS,
        "mock-robinhood-data.csv": ROBINHOOD_FIELDS,
        "mock-robinhood-data-1min.csv": ROBINHOOD_FIELDS,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    for filename, fields in file_fields.items():
        with (output_dir / filename).open(
            "w",
            encoding="utf-8-sig",
            newline="",
        ) as csv_file:
            csv.writer(csv_file, lineterminator="\n").writerow(fields)


def write_snapshot(
    output_dir: Path,
    snapshot: dict[str, list[dict[str, str]]],
    *,
    include_ten_second: bool = True,
    include_minute: bool,
) -> None:
    intervals = (["10sec"] if include_ten_second else []) + (
        ["1min"] if include_minute else []
    )
    for interval in intervals:
        suffix = "" if interval == "10sec" else "-1min"
        append_rows(
            output_dir / f"mock-yfinance-data{suffix}.csv",
            YFINANCE_FIELDS,
            snapshot["yfinance"],
        )
        for provider in ("alpaca", "finhub"):
            append_rows(
                output_dir / f"mock-{provider}-data{suffix}.csv",
                TRADE_FIELDS,
                snapshot["trades"],
            )
        append_rows(
            output_dir / f"mock-robinhood-data{suffix}.csv",
            ROBINHOOD_FIELDS,
            snapshot["robinhood"],
        )


def get_due_intervals(
    now: float,
    next_ten_second: float,
    next_minute: float,
    interval_seconds: float,
) -> tuple[bool, bool, float, float]:
    ten_second_due = now >= next_ten_second
    minute_due = now >= next_minute
    if ten_second_due:
        elapsed_intervals = math.floor(
            (now - next_ten_second) / interval_seconds
        ) + 1
        next_ten_second += elapsed_intervals * interval_seconds
    if minute_due:
        elapsed_minutes = math.floor((now - next_minute) / 60) + 1
        next_minute += elapsed_minutes * 60
    return ten_second_due, minute_due, next_ten_second, next_minute


def stream_mock_data(
    *,
    duration_seconds: float = 600,
    interval_seconds: float = 10,
    output_dir: Path = MOCK_DATA_DIR,
    ticker_file: Path = TICKER_FILE,
) -> None:
    if not math.isfinite(duration_seconds) or duration_seconds <= 0:
        raise ValueError("The stream duration must be a finite positive number.")
    if not math.isfinite(interval_seconds) or interval_seconds <= 0:
        raise ValueError("The stream interval must be a finite positive number.")

    tickers = load_tickers(ticker_file)
    reset_mock_files(output_dir)
    start = time.monotonic()
    end = start + duration_seconds
    next_ten_second = start
    next_minute = start
    sequence = 0

    print(
        f"Streaming mock data for {len(tickers)} tickers into {output_dir} "
        f"for {duration_seconds:g} seconds.",
        flush=True,
    )
    try:
        while min(next_ten_second, next_minute) < end:
            target = min(next_ten_second, next_minute)
            sleep_seconds = target - time.monotonic()
            if sleep_seconds > 0:
                time.sleep(sleep_seconds)

            now = time.monotonic()
            if now >= end:
                break
            (
                ten_second_due,
                minute_due,
                next_ten_second,
                next_minute,
            ) = get_due_intervals(
                now,
                next_ten_second,
                next_minute,
                interval_seconds,
            )
            if not ten_second_due and not minute_due:
                continue
            timestamp = datetime.now(EASTERN)
            snapshot = make_snapshot(tickers, timestamp, sequence)
            write_snapshot(
                output_dir,
                snapshot,
                include_ten_second=ten_second_due,
                include_minute=minute_due,
            )
            sequence += 1

    except KeyboardInterrupt:
        print("\nStopped; generated mock snapshots are preserved.", flush=True)

    print(f"Finished streaming mock data into {output_dir}.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Append generated provider mock snapshots for 10 minutes."
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=600,
        help="stream duration in seconds (default: 600)",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=10,
        help="seconds between 10-second snapshots (default: 10)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=MOCK_DATA_DIR,
        help="directory for provider mock CSVs",
    )
    parser.add_argument(
        "--tickers",
        type=Path,
        default=TICKER_FILE,
        help="JSON file containing symbols and optional names",
    )
    args = parser.parse_args()
    try:
        stream_mock_data(
            duration_seconds=args.duration,
            interval_seconds=args.interval,
            output_dir=args.output_dir,
            ticker_file=args.tickers,
        )
    except (OSError, RuntimeError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
