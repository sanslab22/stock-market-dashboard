import csv
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR / "scripts"))

import fetch_yfinance_stock_data as scraper


EASTERN = ZoneInfo("America/New_York")
PUBLISHED_AT = int(datetime(2026, 12, 4, 16, 0, tzinfo=EASTERN).timestamp())


class FixedDateTime(datetime):
    values: list[datetime] = []

    @classmethod
    def now(cls, tz=None):
        value = cls.values.pop(0)
        return value.astimezone(tz) if tz else value


class ScraperTests(unittest.TestCase):
    def test_fetch_quotes_returns_requested_symbol(self):
        screener_response = {
            "quotes": [{"symbol": "AAPL", "regularMarketPrice": 123.45}],
            "total": 1,
        }
        with (
            patch.object(
                scraper.yf, "screen", return_value=screener_response
            ) as screen,
        ):
            quotes, page_count, missing = scraper.fetch_quotes({"AAPL"})

        screen.assert_called_once()
        self.assertIn("AAPL", quotes)
        self.assertEqual(page_count, 1)
        self.assertEqual(missing, set())

    def test_output_paths_use_session_timestamp_and_requested_suffixes(self):
        started_at = datetime(2026, 12, 6, 9, 30, 2, 123456, tzinfo=EASTERN)

        ten_second, one_minute = scraper.get_output_paths(
            started_at, Path("mock-data")
        )

        self.assertEqual(
            ten_second,
            Path("mock-data/2026-12-06_09-30-02_123456_America_Top_Manufacturers_10sec.csv"),
        )
        self.assertEqual(
            one_minute,
            Path("mock-data/2026-12-06_09-30-02_123456_America_Top_Manufacturers_1min.csv"),
        )

    def test_rows_use_yahoo_publication_time_in_eastern_time(self):
        rows = scraper.rows_for_symbols(
            {"AAPL": "AAPL"},
            {
                "AAPL": {
                    "symbol": "AAPL",
                    "regularMarketPrice": 123.45,
                    "regularMarketTime": PUBLISHED_AT,
                }
            },
        )

        self.assertEqual(rows[0]["DateTime"], "2026-12-04 16:00:00.000000")

    def test_rows_fail_if_yahoo_does_not_supply_publication_time(self):
        with self.assertRaisesRegex(RuntimeError, "regularMarketTime for AAPL"):
            scraper.rows_for_symbols(
                {"AAPL": "AAPL"},
                {"AAPL": {"symbol": "AAPL", "regularMarketPrice": 123.45}},
            )

    def test_first_successful_snapshot_is_written_to_both_files(self):
        quotes = {
            "AAPL": {
                "symbol": "AAPL",
                "regularMarketPrice": 123.45,
                "regularMarketTime": PUBLISHED_AT,
            }
        }
        FixedDateTime.values = [datetime(2026, 12, 5, 20, 0, tzinfo=EASTERN)]
        with (
            patch.object(scraper, "datetime", FixedDateTime),
            patch.object(scraper, "fetch_quotes", return_value=(quotes, 1, set())),
            patch.object(scraper, "write_csv") as write_csv,
        ):
            scraper.update_csv(
                {"AAPL": "AAPL"},
                Path("ten-second.csv"),
                Path("one-minute.csv"),
                None,
            )

        self.assertEqual(
            [call.args[0] for call in write_csv.call_args_list],
            [Path("ten-second.csv"), Path("one-minute.csv")],
        )
        self.assertEqual(
            write_csv.call_args_list[0].args[1][0]["DateTime"],
            "2026-12-04 16:00:00.000000",
        )

    def test_paired_files_have_the_same_csv_columns(self):
        quotes = {
            "AAPL": {
                "symbol": "AAPL",
                "regularMarketPrice": 123.45,
                "regularMarketTime": PUBLISHED_AT,
            }
        }
        FixedDateTime.values = [datetime(2026, 12, 5, 20, 0, tzinfo=EASTERN)]
        with tempfile.TemporaryDirectory() as directory:
            ten_second = Path(directory) / "ten-second.csv"
            one_minute = Path(directory) / "one-minute.csv"
            with (
                patch.object(scraper, "datetime", FixedDateTime),
                patch.object(
                    scraper, "fetch_quotes", return_value=(quotes, 1, set())
                ),
            ):
                scraper.update_csv(
                    {"AAPL": "AAPL"}, ten_second, one_minute, None
                )

            headers = []
            for path in (ten_second, one_minute):
                with path.open(newline="", encoding="utf-8-sig") as csv_file:
                    reader = csv.DictReader(csv_file)
                    headers.append(reader.fieldnames)
                    self.assertEqual(len(list(reader)), 1)

        self.assertEqual(headers, [scraper.CSV_FIELDS, scraper.CSV_FIELDS])

    def test_one_minute_file_gets_only_the_first_snapshot_per_minute(self):
        quotes = {
            "AAPL": {
                "symbol": "AAPL",
                "regularMarketPrice": 123.45,
                "regularMarketTime": PUBLISHED_AT,
            }
        }
        FixedDateTime.values = [
            datetime(2026, 12, 5, 20, 0, 10, tzinfo=EASTERN),
            datetime(2026, 12, 5, 20, 0, 20, tzinfo=EASTERN),
            datetime(2026, 12, 5, 20, 1, 0, tzinfo=EASTERN),
        ]
        minute_bucket = None
        with (
            patch.object(scraper, "datetime", FixedDateTime),
            patch.object(scraper, "fetch_quotes", return_value=(quotes, 1, set())),
            patch.object(scraper, "write_csv") as write_csv,
        ):
            for _ in range(3):
                minute_bucket = scraper.update_csv(
                    {"AAPL": "AAPL"},
                    Path("ten-second.csv"),
                    Path("one-minute.csv"),
                    minute_bucket,
                )

        self.assertEqual(
            [call.args[0] for call in write_csv.call_args_list],
            [
                Path("ten-second.csv"),
                Path("one-minute.csv"),
                Path("ten-second.csv"),
                Path("ten-second.csv"),
                Path("one-minute.csv"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
