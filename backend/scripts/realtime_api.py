import csv
import json
import math
import re
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BACKEND_DIR / "data"
CSV_PATH = DATA_DIR / "fastestUpwardMoversRealTimeData.csv"
ONE_MINUTE_CSV_PATH = DATA_DIR / "2026-12-5-1min_RealTime.csv"
ENDPOINT = "/api/fastest-upward-movers"
ONE_MINUTE_ENDPOINT = "/api/one-minute-market-data"
CHANGE_COLUMNS = {
    "5 Min %": "change5m",
    "15 Min %": "change15m",
    "30 Min %": "change30m",
    "60 Min %": "change60m",
}
REQUIRED_COLUMNS = {"Symbol", "Price", "DateTime", *CHANGE_COLUMNS}
SYMBOL_PATTERN = re.compile(r"^[A-Z0-9.^=-]{1,15}$")
ONE_MINUTE_REQUIRED_COLUMNS = {"Symbol", "Datetime", "Open", "Close"}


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


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 8000), MarketDataHandler)
    print("Serving local market data API at http://127.0.0.1:8000")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping market data API.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
