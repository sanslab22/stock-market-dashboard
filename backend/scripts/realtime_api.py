import argparse
import csv
import json
import math
import re
import signal
import subprocess
import sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import TextIO
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BACKEND_DIR / "data"
MOCK_DATA_DIR = BACKEND_DIR / "mock-data"
REPO_DIR = BACKEND_DIR.parent
YFINANCE_DATA_DIR = DATA_DIR / "yfinance"
PROVIDER_DATA_DIRS = {
    "yfinance": YFINANCE_DATA_DIR,
    "alpaca": DATA_DIR / "alpaca",
    "finnhub": DATA_DIR / "finnhub",
    "robinhood": DATA_DIR / "robinhood",
}
MOCK_PROVIDER_FILES = {
    "yfinance": ("mock-yfinance-data.csv", "mock-yfinance-data-1min.csv"),
    "alpaca": ("mock-alpaca-data.csv", "mock-alpaca-data-1min.csv"),
    "finnhub": ("mock-finnhub-data.csv", "mock-finnhub-data-1min.csv"),
    "robinhood": ("mock-robinhood-data.csv", "mock-robinhood-data-1min.csv"),

}
USE_MOCK_DATA = False
PROVIDER_VALUE_COLUMNS = {
    "yfinance": "Price",
    "alpaca": "Open",
    "finnhub": "Open",
    "robinhood": "Price",
}
FETCH_SCRIPTS = (
    (
        "yfinance",
        [
            sys.executable,
            str(BACKEND_DIR / "scripts" / "fetch_yfinance_stock_data.py"),
            "--output-dir",
            str(YFINANCE_DATA_DIR),
        ],
    ),
    (
        "Alpaca",
        [sys.executable, str(BACKEND_DIR / "scripts" / "alpaca_stream.py")],
    ),
    (
        "Finnhub",
        [sys.executable, str(BACKEND_DIR / "scripts" / "finnhub_stream.py")],
    ),
    (
        "Robinhood",
        [sys.executable, str(BACKEND_DIR / "scripts" / "robinhood_quotes.py")],

    )
)
MOCK_STREAM_COMMAND = [
    sys.executable,
    str(BACKEND_DIR / "tests" / "test_stream_mock_data.py"),
    "--stream",
]
CSV_PATH = DATA_DIR / "fastestUpwardMoversRealTimeData.csv"
ONE_MINUTE_CSV_PATH = DATA_DIR / "2026-12-5-1min_RealTime.csv"
ENDPOINT = "/api/fastest-upward-movers"
ONE_MINUTE_ENDPOINT = "/api/one-minute-market-data"
PROVIDER_ENDPOINTS = {
    "/api/yfinance/market-open": ("yfinance", "10sec"),
    "/api/yfinance/one-minute": ("yfinance", "1min"),
    "/api/alpaca/market-open": ("alpaca", "10sec"),
    "/api/alpaca/one-minute": ("alpaca", "1min"),
    "/api/finnhub/market-open": ("finnhub", "10sec"),
    "/api/finnhub/one-minute": ("finnhub", "1min"),
    "/api/robinhood/market-open": ("robinhood", "10sec"),
    "/api/robinhood/one-minute": ("robinhood", "1min"),
}
CHANGE_COLUMNS = {
    "5 Min %": "change5m",
    "15 Min %": "change15m",
    "30 Min %": "change30m",
    "60 Min %": "change60m",
}
REQUIRED_COLUMNS = {"Symbol", "Price", "DateTime", *CHANGE_COLUMNS}
SYMBOL_PATTERN = re.compile(r"^[A-Z0-9.^=-]{1,15}$")
ONE_MINUTE_REQUIRED_COLUMNS = {"Symbol", "Datetime", "Open", "Close"}
EASTERN = ZoneInfo("America/New_York")
ROBINHOOD_PASSWORD_SUBMITTED = "ROBINHOOD_PASSWORD_SUBMITTED"


def load_ticker_names() -> dict[str, str]:
    ticker_config = BACKEND_DIR / "config" / "filterTicker.json"
    with ticker_config.open("r", encoding="utf-8") as ticker_file:
        config = json.load(ticker_file)
    names = config.get("names", {})
    if not isinstance(names, dict):
        raise ValueError(f"{ticker_config} must contain a 'names' object.")
    return {
        symbol.strip().upper(): name.strip()
        for symbol, name in names.items()
        if isinstance(symbol, str)
        and symbol.strip()
        and isinstance(name, str)
        and name.strip()
    }


def latest_provider_csv_paths(provider: str) -> tuple[Path, Path]:
    if USE_MOCK_DATA:
        ten_second_name, one_minute_name = MOCK_PROVIDER_FILES[provider]
        return (
            MOCK_DATA_DIR / ten_second_name,
            MOCK_DATA_DIR / one_minute_name,
        )

    data_dir = PROVIDER_DATA_DIRS[provider]
    complete_pairs = []
    for ten_second_path in data_dir.glob("*_10sec.csv"):
        stem = ten_second_path.name.removesuffix("_10sec.csv")
        one_minute_path = data_dir / f"{stem}_1min.csv"
        if one_minute_path.is_file():
            complete_pairs.append((stem, ten_second_path, one_minute_path))

    if not complete_pairs:
        raise FileNotFoundError(
            f"No timestamped {provider} CSV pair was found in {data_dir}."
        )

    _, ten_second_path, one_minute_path = max(complete_pairs, key=lambda pair: pair[0])
    return ten_second_path, one_minute_path


def read_provider_rows(
    path: Path, value_column: str, provider: str | None = None
) -> list[dict[str, str | float | None]]:
    ticker_names = load_ticker_names()

    with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)

        if reader.fieldnames is None:
            raise ValueError("The provider market data CSV is empty.")

        required_columns = {"DateTime", "Symbol", value_column}

        # Additional fields for Robinhood.
        if provider == "robinhood":
            required_columns.update({
                "Bid",
                "Ask",
                "PreviousClose",
                "Change",
                "ChangePercent",
                "UpdatedAt",
            })

        missing_columns = required_columns.difference(reader.fieldnames)

        if missing_columns:
            columns = ", ".join(sorted(missing_columns))
            raise ValueError(
                f"The provider market data CSV is missing columns: {columns}."
            )

        timestamped_rows = []

        for line_number, row in enumerate(reader, start=2):

            symbol = (row.get("Symbol") or "").strip().upper()
            price_text = (row.get(value_column) or "").strip()
            date_time = (row.get("DateTime") or "").strip()

            if not symbol or not date_time or price_text in {"", "--"}:
                continue

            if not SYMBOL_PATTERN.fullmatch(symbol):
                raise ValueError(
                    f"Invalid ticker symbol on CSV line {line_number}."
                )

            try:
                timestamp = datetime.fromisoformat(date_time)
                price = float(price_text)

            except ValueError as error:
                raise ValueError(
                    f"Invalid price or DateTime on CSV line {line_number}."
                ) from error

            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=EASTERN)

            timestamp = timestamp.astimezone(EASTERN)

            if not math.isfinite(price) or price <= 0:
                raise ValueError(
                    f"Invalid price on provider market data CSV line {line_number}."
                )

            api_row: dict[str, str | float | None] = {
                "symbol": symbol,
                "name": ticker_names.get(symbol) or symbol,
                "dateTime": timestamp.isoformat(),
                "open": price,
            }

            # Add Robinhood-specific quote information.
            if provider == "robinhood":

                def optional_float(column):
                    value = (row.get(column) or "").strip()

                    if not value:
                        return None

                    try:
                        number = float(value)
                    except ValueError as error:
                        raise ValueError(
                            f"Invalid {column} on CSV line {line_number}."
                        ) from error

                    if not math.isfinite(number):
                        raise ValueError(
                            f"Invalid {column} on CSV line {line_number}."
                        )

                    return number

                api_row.update({
                    "price": price,
                    "lastPrice": price,
                    "bid": optional_float("Bid"),
                    "ask": optional_float("Ask"),
                    "previousClose": optional_float("PreviousClose"),
                    "change": optional_float("Change"),
                    "changePercent": optional_float("ChangePercent"),
                    "updatedAt": row.get("UpdatedAt") or None,
                })

            timestamped_rows.append((timestamp, api_row))

        timestamped_rows.sort(
            key=lambda item: (
                item[0],
                str(item[1]["symbol"])
            )
        )

        return [row for _, row in timestamped_rows]


def forward_stream_output(stream: TextIO) -> None:
    try:
        for line in stream:
            print(line, end="", flush=True)
    finally:
        stream.close()


def start_robinhood_stream(command: list[str]) -> subprocess.Popen[str]:
    process = subprocess.Popen(
        command,
        cwd=REPO_DIR,
        stdout=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    if process.stdout is None:
        raise RuntimeError("Could not read Robinhood stream startup output.")

    for line in process.stdout:
        if line.strip() == ROBINHOOD_PASSWORD_SUBMITTED:
            print(
                "Robinhood password entered; continuing dashboard startup.",
                flush=True,
            )
            Thread(
                target=forward_stream_output,
                args=(process.stdout,),
                daemon=True,
            ).start()
            return process
        print(line, end="", flush=True)

    process.stdout.close()
    print(
        "Robinhood stream exited before password entry; "
        "continuing without Robinhood.",
        flush=True,
    )
    return process


def read_market_rows() -> list[dict[str, str | float]]:
    with CSV_PATH.open("r", encoding="utf-8", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        if reader.fieldnames is None:
            raise ValueError("The market data CSV is empty.")

        missing_columns = REQUIRED_COLUMNS.difference(reader.fieldnames)
        if missing_columns:
            columns = ", ".join(sorted(missing_columns))
            raise ValueError(f"The market data CSV is missing columns: {columns}.")

        rows: list[dict[str, str | float]] = []
        for line_number, row in enumerate(reader, start=2):
            symbol = (row.get("Symbol") or "").strip().upper()
            price_text = (row.get("Price") or "").strip()
            date_time = (row.get("DateTime") or "").strip()
            change_texts = {
                column: (row.get(column) or "").strip()
                for column in CHANGE_COLUMNS
            }
            if (
                not symbol
                or not price_text
                or not date_time
                or any(not value for value in change_texts.values())
            ):
                continue
            if not SYMBOL_PATTERN.fullmatch(symbol):
                raise ValueError(f"Invalid ticker symbol on CSV line {line_number}.")

            try:
                price = float(price_text)
                changes = {
                    api_field: float(change_texts[column])
                    for column, api_field in CHANGE_COLUMNS.items()
                }
                datetime.fromisoformat(date_time)
            except ValueError as error:
                raise ValueError(
                    f"Invalid price, percentage change, or DateTime on CSV line {line_number}."
                ) from error
            if not math.isfinite(price) or any(
                not math.isfinite(change) for change in changes.values()
            ):
                raise ValueError(
                    f"Invalid price or percentage change on CSV line {line_number}."
                )

            rows.append(
                {
                    "symbol": symbol,
                    "price": price,
                    "dateTime": date_time,
                    **changes,
                }
            )
        return rows


def read_one_minute_rows() -> list[dict[str, str | float]]:
    with ONE_MINUTE_CSV_PATH.open(
        "r", encoding="utf-8-sig", newline=""
    ) as csv_file:
        reader = csv.DictReader(csv_file)
        if reader.fieldnames is None:
            raise ValueError("The one-minute market data CSV is empty.")

        missing_columns = ONE_MINUTE_REQUIRED_COLUMNS.difference(reader.fieldnames)
        if missing_columns:
            columns = ", ".join(sorted(missing_columns))
            raise ValueError(
                f"The one-minute market data CSV is missing columns: {columns}."
            )

        timestamped_rows: list[
            tuple[datetime, dict[str, str | float]]
        ] = []
        for line_number, row in enumerate(reader, start=2):
            symbol = (row.get("Symbol") or "").strip().upper()
            date_time = (row.get("Datetime") or "").strip()
            open_text = (row.get("Open") or "").strip()
            close_text = (row.get("Close") or "").strip()
            if not symbol or not date_time or not open_text or not close_text:
                raise ValueError(
                    f"Incomplete one-minute market data on CSV line {line_number}."
                )
            if not SYMBOL_PATTERN.fullmatch(symbol):
                raise ValueError(f"Invalid ticker symbol on CSV line {line_number}.")

            try:
                timestamp = datetime.fromisoformat(date_time)
                opening_price = float(open_text)
                closing_price = float(close_text)
            except ValueError as error:
                raise ValueError(
                    f"Invalid price or Datetime on CSV line {line_number}."
                ) from error
            if (
                not math.isfinite(opening_price)
                or not math.isfinite(closing_price)
                or opening_price <= 0
                or closing_price <= 0
            ):
                raise ValueError(
                    f"Invalid price on one-minute market data CSV line {line_number}."
                )

            timestamped_rows.append(
                (
                    timestamp,
                    {
                        "symbol": symbol,
                        "dateTime": date_time,
                        "open": opening_price,
                        "close": closing_price,
                    },
                )
            )

        timestamped_rows.sort(key=lambda item: (item[0], str(item[1]["symbol"])))
        return [row for _, row in timestamped_rows]


class MarketDataHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        provider_route = PROVIDER_ENDPOINTS.get(path)
        if provider_route is not None:
            provider, interval = provider_route
            try:
                ten_second_path, one_minute_path = latest_provider_csv_paths(provider)
                csv_path = ten_second_path if interval == "10sec" else one_minute_path
                rows = read_provider_rows(
                    csv_path,
                    PROVIDER_VALUE_COLUMNS[provider],
                    provider=provider,
                )
            except FileNotFoundError as error:
                self._send_json(503, {"error": str(error)})
                return
            except (OSError, ValueError, csv.Error) as error:
                self._send_json(500, {"error": str(error)})
                return

            self._send_json(200, {"rows": rows})
            return

        if path == ONE_MINUTE_ENDPOINT:
            try:
                rows = read_one_minute_rows()
            except FileNotFoundError:
                self._send_json(
                    503, {"error": "The one-minute market data CSV was not found."}
                )
                return
            except (OSError, ValueError, csv.Error) as error:
                self._send_json(500, {"error": str(error)})
                return

            self._send_json(200, {"rows": rows})
            return

        if path != ENDPOINT:
            self._send_json(404, {"error": "Not found."})
            return

        try:
            rows = read_market_rows()
        except FileNotFoundError:
            self._send_json(503, {"error": "The market data CSV was not found."})
            return
        except (OSError, ValueError, csv.Error) as error:
            self._send_json(500, {"error": str(error)})
            return

        self._send_json(
            200,
            {"currentTime": int(datetime.now().timestamp() * 1000), "rows": rows},
        )

    def _send_json(self, status: int, payload: dict[str, object]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main(mock_mode: bool = False) -> None:
    global USE_MOCK_DATA
    USE_MOCK_DATA = mock_mode

    server: ThreadingHTTPServer | None = None
    stream_processes: list[subprocess.Popen[bytes] | subprocess.Popen[str]] = []

    def handle_sigterm(_signum, _frame) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, handle_sigterm)
    print("Serving local market data API at http://127.0.0.1:8010")
    try:
        startup_scripts = (
            (("generated mock", MOCK_STREAM_COMMAND),)
            if mock_mode
            else (
                next(script for script in FETCH_SCRIPTS if script[0] == "Robinhood"),
                *(
                    script
                    for script in FETCH_SCRIPTS
                    if script[0] != "Robinhood"
                ),
            )
        )
        for name, command in startup_scripts:
            process = (
                start_robinhood_stream(command)
                if name == "Robinhood"
                else subprocess.Popen(command, cwd=REPO_DIR)
            )
            stream_processes.append(process)
            print(f"Started {name} data stream.")
        server = ThreadingHTTPServer(("127.0.0.1", 8010), MarketDataHandler)
        print("Serving local market data API at http://127.0.0.1:8010")
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping market data API.")
    finally:
        if server is not None:
            server.server_close()
        for process in reversed(stream_processes):
            if process.poll() is not None:
                continue
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the local market data API.")
    parser.add_argument(
        "--mock",
        action="store_true",
        help="serve generated provider mock CSVs instead of starting live streams",
    )
    arguments = parser.parse_args()
    main(mock_mode=arguments.mock)
