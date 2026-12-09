import csv
import json
import os
import signal
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
import logging

import websocket
from dotenv import load_dotenv


SCRIPT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = SCRIPT_DIR.parent
REPO_DIR = BACKEND_DIR.parent
TICKER_FILE = BACKEND_DIR / "config" / "filterTicker.json"
DATA_DIR = BACKEND_DIR / "data" / "finnhub"
ENV_FILE = REPO_DIR / ".env"
REFRESH_SECONDS = 10
RECONNECT_SECONDS = 5
BASE_URL = "wss://ws.finnhub.io"
CSV_FIELDS = ["DateTime", "Symbol", "Open"]

DATA_DIR.mkdir(parents=True, exist_ok=True)

LOG_FILE = DATA_DIR / "finnhub.log"

logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s: %(message)s",
    encoding="utf-8",
)

logger = logging.getLogger(__name__)

load_dotenv(ENV_FILE)

prices: dict[str, dict[str, object | None]] = {}
data_lock = threading.Lock()
stop_event = threading.Event()
ws_app: websocket.WebSocketApp | None = None
tickers: list[str] = []


def load_tickers() -> list[str]:
    with TICKER_FILE.open(encoding="utf-8") as ticker_file:
        config = json.load(ticker_file)

    raw_tickers = config.get("symbols", config.get("tickers"))
    if not isinstance(raw_tickers, list):
        raise ValueError(f"{TICKER_FILE} must contain a 'symbols' array.")

    loaded_tickers = list(
        dict.fromkeys(
            ticker.strip().upper()
            for ticker in raw_tickers
            if isinstance(ticker, str) and ticker.strip()
        )
    )
    if not loaded_tickers:
        raise ValueError(f"{TICKER_FILE} contains no ticker symbols.")
    return loaded_tickers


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


def current_snapshot() -> list[dict[str, str | float]]:
    with data_lock:
        snapshot = {symbol: prices[symbol].copy() for symbol in tickers}

    rows = []
    for symbol in tickers:
        data = snapshot[symbol]
        price = data["last_price"]
        timestamp_ms = data["trade_time"]
        if not isinstance(price, (int, float)) or not isinstance(timestamp_ms, int):
            continue
        trade_time = datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc)
        rows.append(
            {
                "DateTime": trade_time.isoformat(),
                "Symbol": symbol,
                "Open": price,
            }
        )
    return rows


def on_open(ws) -> None:
    logger.info("Connected to Finnhub WebSocket.")

    print("Connected to Finnhub WebSocket.", flush=True)

    for symbol in tickers:
        ws.send(json.dumps({
            "type": "subscribe",
            "symbol": symbol,
        }))

    logger.info("Subscribed to %s symbols.", len(tickers))


def on_message(_ws, message: str) -> None:
    try:
        response = json.loads(message)

    except json.JSONDecodeError:
        logger.exception("Invalid Finnhub WebSocket message.")
        return

    if response.get("type") == "error":
        logger.error("Finnhub API error: %s", response)
        print(f"Finnhub error: {response}", file=sys.stderr, flush=True)
        return

    if response.get("type") != "trade":
        return

    received = 0

    with data_lock:
        for trade in response.get("data", []):

            symbol = trade.get("s")
            price = trade.get("p")
            timestamp_ms = trade.get("t")

            if (
                symbol in prices
                and isinstance(price, (int, float))
                and isinstance(timestamp_ms, int)
            ):
                prices[symbol]["last_price"] = price
                prices[symbol]["trade_time"] = timestamp_ms
                received += 1

    if received:
        logger.debug("Received %s trade updates.", received)


def on_error(_ws, error) -> None:
    logger.error("Finnhub WebSocket error: %s", error)
    print(
        f"Finnhub WebSocket error: {error}",
        file=sys.stderr,
        flush=True,
    )


def on_close(_ws, close_status_code, close_msg) -> None:
    logger.warning(
        "Finnhub WebSocket disconnected. Code: %s, Message: %s",
        close_status_code,
        close_msg,
    )

    print(
        f"Finnhub WebSocket disconnected ({close_status_code}): {close_msg}",
        flush=True,
    )

def websocket_worker(api_key: str) -> None:
    global ws_app
    url = f"{BASE_URL}?{urlencode({'token': api_key})}"
    while not stop_event.is_set():
        ws_app = websocket.WebSocketApp(
            url,
            on_open=on_open,
            on_message=on_message,
            on_error=on_error,
            on_close=on_close,
        )
        ws_app.run_forever(ping_interval=20, ping_timeout=10)
        if not stop_event.is_set():
            logger.warning(
                "Finnhub disconnected. Reconnecting in %s seconds.",
                RECONNECT_SECONDS,
            )

            print(
                f"Reconnecting to Finnhub in {RECONNECT_SECONDS} seconds.",
                flush=True,
            )

    stop_event.wait(RECONNECT_SECONDS)


def stop_on_sigterm(_signum, _frame) -> None:
    raise KeyboardInterrupt


def main() -> None:
    global tickers
    api_key = os.getenv("FINHUB_API_KEY") or os.getenv("FINNHUB_API_KEY")
    if not api_key:
        raise RuntimeError(
            "Finnhub API key is missing. Set FINHUB_API_KEY in the root .env file."
        )

    tickers = load_tickers()
    logger.info("Starting Finnhub data collector.")
    logger.info("Loaded %s ticker symbols: %s", len(tickers), tickers)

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

    logger.info("Created 10-second CSV: %s", ten_second_path)
    logger.info("Created 1-minute CSV: %s", one_minute_path)

    signal.signal(signal.SIGTERM, stop_on_sigterm)
    worker = threading.Thread(
        target=websocket_worker,
        args=(api_key,),
        daemon=True,
    )
    worker.start()
    logger.info("Finnhub WebSocket worker started.")
    print(
        f"Finnhub stream started for {len(tickers)} symbols; "
        f"writing snapshots to {DATA_DIR}.",
        flush=True,
    )

    last_minute_bucket = None
    try:
        while not stop_event.wait(REFRESH_SECONDS):
            rows = current_snapshot()
            if not rows:
                logger.warning("No Finnhub trades received yet.")
                print("Finnhub has not delivered any trades yet.", flush=True)
                continue

            append_snapshot(ten_second_path, rows)
            logger.info(
                "Saved %s trade snapshots to 10-second CSV.",
                len(rows),
            )
            minute_bucket = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
            if minute_bucket != last_minute_bucket:
                append_snapshot(one_minute_path, rows)
                logger.info(
                    "Saved %s trade snapshots to 1-minute CSV.",
                    len(rows),
                )
                last_minute_bucket = minute_bucket
            print(f"Saved {len(rows)} Finnhub trade snapshots.", flush=True)
    except KeyboardInterrupt:
        logger.info("Finnhub collector stopped by user.")
        print("\nStopping Finnhub stream.", flush=True)

    finally:
        stop_event.set()

        if ws_app is not None:
            ws_app.close()

        worker.join(timeout=5)
        logger.info("Finnhub collector shutdown completed.")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("Finnhub application terminated.")
        sys.exit(1)
