import csv
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR / "scripts"))

import stream_mock_data
import stream_provider_mock_data


EASTERN = ZoneInfo("America/New_York")


def create_snapshot(timestamp: str) -> list[list[str]]:
    return [[symbol, "1.0", timestamp] for symbol in stream_mock_data.TICKERS]


def create_minute_snapshot(timestamp: str) -> list[list[str]]:
    return [["FRMI", timestamp], ["QNT", timestamp]]


class MockDataStreamerTests(unittest.TestCase):
    def test_resume_offset_skips_existing_complete_snapshot(self):
        first = create_snapshot("2026-12-05 12:21:41")
        second = create_snapshot("2026-12-05 12:21:51")

        self.assertEqual(
            stream_mock_data.get_resume_offset(first + second, first),
            stream_mock_data.ROWS_PER_SNAPSHOT,
        )

    def test_resume_offset_rejects_partial_snapshot(self):
        rows = create_snapshot("2026-12-05 12:21:41")

        with self.assertRaisesRegex(ValueError, "partial snapshot"):
            stream_mock_data.get_resume_offset(rows, rows[:3])

    def test_minute_resume_offset_skips_existing_timestamp_group(self):
        first = create_minute_snapshot("2026-12-04T09:30:00-05:00")
        second = create_minute_snapshot("2026-12-04T09:31:00-05:00")

        self.assertEqual(
            stream_mock_data.get_minute_resume_offset(
                [first, second], first, symbol_index=0, time_index=1
            ),
            1,
        )

    def test_minute_resume_offset_rejects_partial_timestamp_group(self):
        first = create_minute_snapshot("2026-12-04T09:30:00-05:00")

        with self.assertRaisesRegex(ValueError, "partial snapshot"):
            stream_mock_data.get_minute_resume_offset(
                [first], first[:1], symbol_index=0, time_index=1
            )

    def test_append_snapshot_appends_rows_without_another_header(self):
        rows = create_snapshot("2026-12-05 12:21:41")
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "realtime.csv"
            output_path.write_text("Symbol,Price,DateTime\n", encoding="utf-8")

            stream_mock_data.append_snapshot(output_path, rows)

            lines = output_path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), stream_mock_data.ROWS_PER_SNAPSHOT + 1)
        self.assertEqual(lines[1].split(",")[0], "ANT")
        self.assertEqual(lines[-1].split(",")[0], "JPM")

    def test_append_snapshot_separates_unterminated_existing_line(self):
        rows = create_snapshot("2026-12-05 12:21:41")
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "realtime.csv"
            output_path.write_text("Symbol,Price,DateTime", encoding="utf-8")

            stream_mock_data.append_snapshot(output_path, rows)

            lines = output_path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), stream_mock_data.ROWS_PER_SNAPSHOT + 1)
        self.assertEqual(lines[0], "Symbol,Price,DateTime")
        self.assertEqual(lines[1].split(",")[0], "ANT")
        self.assertEqual(lines[-1].split(",")[0], "JPM")


class ProviderMockDataTests(unittest.TestCase):
    def test_minute_snapshots_are_scheduled_60_seconds_apart(self):
        first = stream_provider_mock_data.get_due_intervals(
            100, 100, 100, 10
        )
        ten_second_only = stream_provider_mock_data.get_due_intervals(
            110, first[2], first[3], 10
        )
        second = stream_provider_mock_data.get_due_intervals(
            160, ten_second_only[2], ten_second_only[3], 10
        )

        self.assertEqual(first, (True, True, 110, 160))
        self.assertEqual(ten_second_only, (True, False, 120, 160))
        self.assertEqual(second, (True, True, 170, 220))

    def test_generated_prices_move_up_and_down_over_time(self):
        tickers = stream_provider_mock_data.load_tickers()
        timestamp = datetime(2026, 12, 6, 10, 0, tzinfo=EASTERN)
        prices = [
            float(
                stream_provider_mock_data.make_snapshot(
                    tickers,
                    timestamp,
                    sequence=sequence,
                )["trades"][0]["Open"]
            )
            for sequence in range(40)
        ]
        changes = [right - left for left, right in zip(prices, prices[1:])]

        self.assertTrue(any(change > 0 for change in changes))
        self.assertTrue(any(change < 0 for change in changes))
        self.assertGreater(len(set(changes)), 2)

    def test_reset_clears_provider_csvs_but_preserves_ticker_filter(self):
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            ticker_filter = output_dir / "filterTicker.json"
            ticker_filter.write_text('{"symbols":["LLY"]}\n', encoding="utf-8")
            unrelated_file = output_dir / "other.csv"
            unrelated_file.write_text("keep this\n", encoding="utf-8")
            for provider in ("yfinance", "alpaca", "finhub", "robinhood"):
                for suffix in ("", "-1min"):
                    (output_dir / f"mock-{provider}-data{suffix}.csv").write_text(
                        "old data\n",
                        encoding="utf-8",
                    )

            stream_provider_mock_data.reset_mock_files(output_dir)

            self.assertEqual(
                ticker_filter.read_text(encoding="utf-8"),
                '{"symbols":["LLY"]}\n',
            )
            self.assertEqual(
                unrelated_file.read_text(encoding="utf-8"),
                "keep this\n",
            )
            for provider in ("yfinance", "alpaca", "finhub"):
                fields = (
                    stream_provider_mock_data.YFINANCE_FIELDS
                    if provider == "yfinance"
                    else (
                        stream_provider_mock_data.ROBINHOOD_FIELDS
                        if provider == "robinhood"
                        else stream_provider_mock_data.TRADE_FIELDS
                    )
                )
                for suffix in ("", "-1min"):
                    path = output_dir / f"mock-{provider}-data{suffix}.csv"
                    with path.open(encoding="utf-8-sig", newline="") as csv_file:
                        self.assertEqual(list(csv.reader(csv_file)), [fields])

    def test_generated_snapshot_appends_all_provider_files(self):
        tickers = stream_provider_mock_data.load_tickers()
        timestamp = datetime(2026, 12, 6, 10, 0, tzinfo=EASTERN)
        snapshot = stream_provider_mock_data.make_snapshot(
            tickers,
            timestamp,
            sequence=0,
        )

        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            stream_provider_mock_data.write_snapshot(
                output_dir,
                snapshot,
                include_minute=True,
            )
            stream_provider_mock_data.write_snapshot(
                output_dir,
                stream_provider_mock_data.make_snapshot(
                    tickers,
                    timestamp.replace(second=10),
                    sequence=1,
                ),
                include_minute=False,
            )

            for provider in ("yfinance", "alpaca", "finhub", "robinhood"):
                fields = (
                    stream_provider_mock_data.YFINANCE_FIELDS
                    if provider == "yfinance"
                    else (
                        stream_provider_mock_data.ROBINHOOD_FIELDS
                        if provider == "robinhood"
                        else stream_provider_mock_data.TRADE_FIELDS
                    )
                )
                ten_second_path = output_dir / f"mock-{provider}-data.csv"
                minute_path = output_dir / f"mock-{provider}-data-1min.csv"
                for path, expected_rows in (
                    (ten_second_path, len(tickers) * 2),
                    (minute_path, len(tickers)),
                ):
                    with path.open(encoding="utf-8-sig", newline="") as csv_file:
                        reader = csv.reader(csv_file)
                        self.assertEqual(next(reader), fields)
                        rows = list(reader)
                    self.assertEqual(len(rows), expected_rows)
                    self.assertEqual(
                        {row[1] for row in rows},
                        {symbol for symbol, _ in tickers},
                    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--stream"]:
        stream_provider_mock_data.stream_mock_data()
    else:
        unittest.main()
