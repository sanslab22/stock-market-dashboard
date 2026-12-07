import csv
import json
import os
import signal
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from alpaca.data.enums import DataFeed
from alpaca.data.live import StockDataStream
from dotenv import load_dotenv


SCRIPT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = SCRIPT_DIR.parent
REPO_DIR = BACKEND_DIR.parent
TICKER_FILE = BACKEND_DIR / "config" / "filterTicker.json"
DATA_DIR = BACKEND_DIR / "data" / "alpaca"
ENV_FILE = REPO_DIR / ".env"
REFRESH_SECONDS = 10
MAX_SYMBOLS = 30
CSV_FIELDS = ["DateTime", "Symbol", "Open"]

load_dotenv(ENV_FILE)

prices: dict[str, dict[str, object | None]] = {}
data_lock = threading.Lock()


def load_tickers() -> list[str]:
    with TICKER_FILE.open(encoding="utf-8") as ticker_file:
        config = json.load(ticker_file)

    raw_tickers = config.get("symbols", config.get("tickers"))
    if not isinstance(raw_tickers, list):
        raise ValueError(f"{TICKER_FILE} must contain a 'symbols' array.")

    tickers = list(
        dict.fromkeys(
            ticker.strip().upper()
            for ticker in raw_tickers
            if isinstance(ticker, str) and ticker.strip()
        )
    )
    if not tickers:
        raise ValueError(f"{TICKER_FILE} contains no ticker symbols.")
    return tickers[:MAX_SYMBOLS]


def get_output_paths(started_at: datetime) -> tuple[Path, Path]:
    timestamp = started_at.strftime("%Y-%m-%d_%H-%M-%S_%f")
    return (
        DATA_DIR / f"{timestamp}_10sec.csv",
        DATA_DIR / f"{timestamp}_1min.csv",
    )


def ensure_csv_header(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size:
        with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            fields = next(csv.reader(csv_file), [])
        if fields != CSV_FIELDS:
            raise RuntimeError(f"Cannot append to {path}: columns do not match.")
        return

    with path.open("w", encoding="utf-8", newline="") as csv_file:
        csv.DictWriter(csv_file, fieldnames=CSV_FIELDS).writeheader()


def append_snapshot(path: Path, rows: list[dict[str, str | float]]) -> None:
    ensure_csv_header(path)
    if not rows:
        return
    with path.open("a", encoding="utf-8", newline="") as csv_file:
        csv.DictWriter(csv_file, fieldnames=CSV_FIELDS).writerows(rows)


def current_snapshot(tickers: list[str]) -> list[dict[str, str | float]]:
    with data_lock:
        snapshot = {symbol: prices[symbol].copy() for symbol in tickers}

    rows = []
    for symbol in tickers:
        data = snapshot[symbol]
        price = data["last_price"]
        trade_time = data["trade_time"]
        if not isinstance(price, (int, float)) or not isinstance(trade_time, datetime):
            continue
        rows.append(
            {
                "DateTime": trade_time.astimezone(timezone.utc).isoformat(),
                "Symbol": symbol,
                "Open": price,
            }
        )
    return rows


async def handle_trade(trade) -> None:
    with data_lock:
        prices[trade.symbol]["last_price"] = trade.price
        prices[trade.symbol]["trade_time"] = trade.timestamp


def run_stream(stream: StockDataStream) -> None:
    try:
        stream.run()
    except Exception as error:
        print(f"Alpaca stream stopped: {error}", file=sys.stderr, flush=True)


def stop_on_sigterm(_signum, _frame) -> None:
    raise KeyboardInterrupt


def main() -> None:
    api_key = os.getenv("ALPACA_API_KEY") or os.getenv("APCA_API_KEY_ID")
    api_secret = os.getenv("ALPACA_API_SECRET") or os.getenv("APCA_API_SECRET_KEY")
    if not api_key or not api_secret:
        raise RuntimeError(
            "Alpaca credentials are missing. Set ALPACA_API_KEY and "
            "ALPACA_API_SECRET in the root .env file."
        )

    tickers = load_tickers()
    prices.update(
        {
            symbol: {"last_price": None, "trade_time": None}
            for symbol in tickers
        }
    )
    ten_second_path, one_minute_path = get_output_paths(
        datetime.now(timezone.utc)
    )
    ensure_csv_header(ten_second_path)
    ensure_csv_header(one_minute_path)

    stream = StockDataStream(api_key, api_secret, feed=DataFeed.IEX)
    stream.subscribe_trades(handle_trade, *tickers)
    stream_thread = threading.Thread(
        target=run_stream,
        args=(stream,),
        daemon=True,
    )
    signal.signal(signal.SIGTERM, stop_on_sigterm)
    stream_thread.start()

    print(
        f"Alpaca stream started for {len(tickers)} symbols; "
        f"writing snapshots to {DATA_DIR}.",
        flush=True,
    )
    last_minute_bucket = None
    try:
        while True:
            time.sleep(REFRESH_SECONDS)
            rows = current_snapshot(tickers)
            if not rows:
                print("Alpaca has not delivered any trades yet.", flush=True)
                continue

            append_snapshot(ten_second_path, rows)
            minute_bucket = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
            if minute_bucket != last_minute_bucket:
                append_snapshot(one_minute_path, rows)
                last_minute_bucket = minute_bucket
            print(f"Saved {len(rows)} Alpaca trade snapshots.", flush=True)
    except KeyboardInterrupt:
        print("\nStopping Alpaca stream.", flush=True)
    finally:
        stream.stop()
        stream_thread.join(timeout=5)


if __name__ == "__main__":
    main()
