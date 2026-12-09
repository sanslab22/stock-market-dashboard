
import csv
import os
import sys
import json
import time
import logging
from pathlib import Path
from datetime import datetime, timezone
from getpass import getpass

import robin_stocks.robinhood as rh
from dotenv import load_dotenv


# ---------------------------------------------------------
# Configuration
# ---------------------------------------------------------

SCRIPT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = SCRIPT_DIR.parent
REPO_DIR = BACKEND_DIR.parent

TICKER_FILE = BACKEND_DIR / "config" / "filterTicker.json"
DATA_DIR = BACKEND_DIR / "data" / "robinhood"
ENV_FILE = REPO_DIR / ".env"

DATA_DIR.mkdir(parents=True, exist_ok=True)

load_dotenv(ENV_FILE)

USERNAME = os.getenv("ROBINHOOD_USERNAME")

BATCH_SIZE = int(os.getenv("QUOTE_BATCH_SIZE", "50"))
REFRESH_SECONDS = 10

LOG_FILE = DATA_DIR / "robinhood.log"

CSV_FIELDS = [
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

logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s: %(message)s"
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------
# Load ticker symbols
# ---------------------------------------------------------

def load_tickers():

    if not TICKER_FILE.exists():
        raise FileNotFoundError(
            f"Ticker file not found: {TICKER_FILE}"
        )

    with TICKER_FILE.open("r", encoding="utf-8") as file:
        data = json.load(file)

    raw_tickers = data.get(
        "symbols",
        data.get("tickers")
    ) if isinstance(data, dict) else data

    if not isinstance(raw_tickers, list):
        raise ValueError(
            f"{TICKER_FILE} must contain a 'symbols' or 'tickers' array."
        )

    tickers = list(
        dict.fromkeys(
            symbol.strip().upper()
            for symbol in raw_tickers
            if isinstance(symbol, str) and symbol.strip()
        )
    )

    if not tickers:
        raise ValueError("No valid tickers found.")

    return tickers


# ---------------------------------------------------------
# Robinhood login
# ---------------------------------------------------------

def connect_robinhood():

    if not USERNAME:
        raise ValueError(
            "ROBINHOOD_USERNAME is missing from root .env"
        )

    print("\nConnecting to Robinhood...")

    password = getpass("Enter Robinhood password: ")
    print("ROBINHOOD_PASSWORD_SUBMITTED", flush=True)

    try:
        result = rh.login(
            username=USERNAME,
            password=password,
            store_session=True
        )

        if not result or not result.get("access_token"):
            raise RuntimeError(
                "Robinhood authentication failed."
            )

        print("Robinhood authentication successful.\n")

        return True

    except Exception as exc:
        logger.exception("Robinhood login failed")
        raise RuntimeError(
            f"Robinhood authentication failed: {exc}"
        )


# ---------------------------------------------------------
# CSV output paths
# ---------------------------------------------------------

def get_output_paths(started_at: datetime):

    timestamp = started_at.strftime(
        "%Y-%m-%d_%H-%M-%S_%f"
    )

    return (
        DATA_DIR / f"{timestamp}_10sec.csv",
        DATA_DIR / f"{timestamp}_1min.csv",
    )


# ---------------------------------------------------------
# CSV utilities
# ---------------------------------------------------------

def ensure_csv_header(path: Path):

    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists() and path.stat().st_size:

        with path.open(
            "r",
            encoding="utf-8-sig",
            newline=""
        ) as csv_file:

            fields = next(csv.reader(csv_file), [])

        if fields != CSV_FIELDS:
            raise RuntimeError(
                f"Cannot append to {path}: columns do not match."
            )

        return

    with path.open(
        "w",
        encoding="utf-8",
        newline=""
    ) as csv_file:

        writer = csv.DictWriter(
            csv_file,
            fieldnames=CSV_FIELDS
        )

        writer.writeheader()


def append_snapshot(path: Path, rows):

    ensure_csv_header(path)

    if not rows:
        return

    with path.open(
        "a",
        encoding="utf-8",
        newline=""
    ) as csv_file:

        writer = csv.DictWriter(
            csv_file,
            fieldnames=CSV_FIELDS
        )

        writer.writerows(rows)


# ---------------------------------------------------------
# Utility functions
# ---------------------------------------------------------

def to_float(value):

    try:
        if value is None or value == "":
            return None

        return float(value)

    except (ValueError, TypeError):
        return None


def format_price(value):

    number = to_float(value)

    if number is None:
        return "N/A"

    return f"${number:,.2f}"


def format_change(last_price, previous_close):

    last = to_float(last_price)
    previous = to_float(previous_close)

    if last is None or previous is None or previous == 0:
        return "N/A"

    difference = last - previous
    percentage = (difference / previous) * 100

    return f"{difference:+.2f} ({percentage:+.2f}%)"


def format_timestamp(value):

    if not value:
        return "N/A"

    try:
        dt = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        return dt.astimezone().strftime(
            "%Y-%m-%d %H:%M:%S %Z"
        )

    except Exception:
        return str(value)


# ---------------------------------------------------------
# Retrieve batch quotes
# ---------------------------------------------------------

def get_batch_quotes(tickers):

    all_quotes = []

    for start in range(0, len(tickers), BATCH_SIZE):

        batch = tickers[start:start + BATCH_SIZE]

        try:
            quotes = rh.get_quotes(batch)

            if quotes:
                all_quotes.extend(
                    quote for quote in quotes if quote
                )

        except Exception as exc:

            logger.exception(
                "Quote retrieval failed for batch: %s",
                batch
            )

            print(
                f"\nError retrieving batch {batch}: {exc}"
            )

    return all_quotes


# ---------------------------------------------------------
# Convert quotes into CSV snapshot rows
# ---------------------------------------------------------

def current_snapshot(tickers, quotes, captured_at):

    quote_map = {}

    for quote in quotes:

        symbol = quote.get("symbol")

        if symbol:
            quote_map[symbol.upper()] = quote

    rows = []

    for ticker in tickers:

        quote = quote_map.get(ticker)

        if not quote:
            continue

        last_price = quote.get("last_trade_price")

        # Use extended-hours price when regular price
        # is unavailable.
        if not last_price:
            last_price = quote.get(
                "last_extended_hours_trade_price"
            )

        bid = quote.get("bid_price")
        ask = quote.get("ask_price")
        previous_close = quote.get("previous_close")

        last = to_float(last_price)
        previous = to_float(previous_close)

        if last is not None and previous is not None:
            change = last - previous

            change_percent = (
                (change / previous) * 100
                if previous != 0 else None
            )
        else:
            change = None
            change_percent = None

        rows.append(
            {
                "DateTime": captured_at.isoformat(),
                "Symbol": ticker,
                "Price": last,
                "Bid": to_float(bid),
                "Ask": to_float(ask),
                "PreviousClose": previous,
                "Change": change,
                "ChangePercent": change_percent,
                "UpdatedAt": quote.get("updated_at"),
            }
        )

    return rows


# ---------------------------------------------------------
# Display quotes
# ---------------------------------------------------------

def display_quotes(tickers, quotes):

    quote_map = {}

    for quote in quotes:

        symbol = quote.get("symbol")

        if symbol:
            quote_map[symbol.upper()] = quote

    now = datetime.now().astimezone()

    print("\n" + "=" * 135)
    print("ROBINHOOD STOCK QUOTE MONITOR")
    print(f"Local time: {now.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    print(f"Number of tickers: {len(tickers)}")
    print("=" * 135)

    header = (
        f"{'TICKER':<9}"
        f"{'LAST PRICE':>14}"
        f"{'BID':>13}"
        f"{'ASK':>13}"
        f"{'PREV CLOSE':>14}"
        f"{'CHANGE':>23}"
        f"{'UPDATED':>28}"
    )

    print(header)
    print("-" * 135)

    for ticker in tickers:

        quote = quote_map.get(ticker)

        if not quote:
            print(f"{ticker:<9}{'QUOTE UNAVAILABLE':>20}")
            continue

        last_price = quote.get("last_trade_price")

        if not last_price:
            last_price = quote.get(
                "last_extended_hours_trade_price"
            )

        bid = quote.get("bid_price")
        ask = quote.get("ask_price")
        previous_close = quote.get("previous_close")

        change = format_change(
            last_price,
            previous_close
        )

        updated = format_timestamp(
            quote.get("updated_at")
        )

        print(
            f"{ticker:<9}"
            f"{format_price(last_price):>14}"
            f"{format_price(bid):>13}"
            f"{format_price(ask):>13}"
            f"{format_price(previous_close):>14}"
            f"{change:>23}"
            f"{updated:>28}"
        )

    print("-" * 135)


# ---------------------------------------------------------
# Main quote monitor
# ---------------------------------------------------------

def run_quote_monitor():

    tickers = load_tickers()

    print(f"Loaded {len(tickers)} tickers from {TICKER_FILE}")

    connect_robinhood()

    ten_second_path, one_minute_path = get_output_paths(
        datetime.now(timezone.utc)
    )

    ensure_csv_header(ten_second_path)
    ensure_csv_header(one_minute_path)

    print("Starting quote monitor...")
    print(f"Refresh interval: {REFRESH_SECONDS} seconds")
    print(f"Saving data to: {DATA_DIR}")
    print("Press CTRL+C to stop.\n")

    cycle = 0
    last_minute_bucket = None

    try:

        while True:

            cycle += 1

            quotes = get_batch_quotes(tickers)

            captured_at = datetime.now(timezone.utc)

            rows = current_snapshot(
                tickers,
                quotes,
                captured_at
            )

            # Clear previous terminal screen.
            os.system("cls" if os.name == "nt" else "clear")

            print(f"Refresh cycle: {cycle}")

            display_quotes(tickers, quotes)

            if not rows:
                print(
                    "\nRobinhood has not returned any valid quotes.",
                    flush=True
                )
            else:

                # Save every 10-second snapshot.
                append_snapshot(
                    ten_second_path,
                    rows
                )

                # Save one snapshot per minute.
                minute_bucket = captured_at.strftime(
                    "%Y-%m-%d %H:%M"
                )

                if minute_bucket != last_minute_bucket:

                    append_snapshot(
                        one_minute_path,
                        rows
                    )

                    last_minute_bucket = minute_bucket

                print(
                    f"\nSaved {len(rows)} Robinhood snapshots.",
                    flush=True
                )

                logger.info(
                    "Saved %s quote snapshots.",
                    len(rows)
                )

            print(
                f"\nNext refresh in {REFRESH_SECONDS} seconds..."
            )

            time.sleep(REFRESH_SECONDS)

    except KeyboardInterrupt:

        print("\n\nQuote monitoring stopped by user.")

    except Exception as exc:

        logger.exception("Quote monitor error")

        print(f"\nQuote monitor error: {exc}")

        raise

    finally:

        try:
            rh.logout()
        except Exception:
            pass

        print("Robinhood session closed.")


# ---------------------------------------------------------
# Application entry point
# ---------------------------------------------------------

if __name__ == "__main__":

    try:
        run_quote_monitor()

    except Exception as exc:

        logger.exception("Application startup failed")

        print(f"\nUnable to start quote monitor: {exc}")

        sys.exit(1)