import csv
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR / "scripts"))

import realtime_api


class OneMinuteMarketDataTests(unittest.TestCase):
    def test_reads_and_sorts_minute_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            csv_path = Path(directory) / "minute-data.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
                writer = csv.writer(csv_file)
                writer.writerow(["Symbol", "Datetime", "Open", "Close"])
                writer.writerow(
                    ["QNT", "2026-12-04 09:31:00-05:00", "53.65", "53.78"]
                )
                writer.writerow(
                    ["FRMI", "2026-12-04 09:30:00-05:00", "2.58", "2.62"]
                )

            with patch.object(realtime_api, "ONE_MINUTE_CSV_PATH", csv_path):
                rows = realtime_api.read_one_minute_rows()

        self.assertEqual(
            rows,
            [
                {
                    "symbol": "FRMI",
                    "dateTime": "2026-12-04 09:30:00-05:00",
                    "open": 2.58,
                    "close": 2.62,
                },
                {
                    "symbol": "QNT",
                    "dateTime": "2026-12-04 09:31:00-05:00",
                    "open": 53.65,
                    "close": 53.78,
                },
            ],
        )


class ManufacturerMarketDataTests(unittest.TestCase):
    def test_mock_mode_uses_fixed_provider_csv_pairs(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            with (
                patch.object(realtime_api, "USE_MOCK_DATA", True),
                patch.object(realtime_api, "MOCK_DATA_DIR", data_dir),
            ):
                paths = realtime_api.latest_provider_csv_paths("yfinance")

        self.assertEqual(
            [path.name for path in paths],
            ["mock-yfinance-data.csv", "mock-yfinance-data-1min.csv"],
        )

    def test_selects_latest_complete_provider_pair(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            for timestamp in (
                "2026-12-05_09-30-00_000001",
                "2026-12-06_09-30-00_000001",
            ):
                for interval in ("10sec", "1min"):
                    (data_dir / f"{timestamp}_{interval}.csv").touch()
            (data_dir / "2026-12-07_09-30-00_000001_10sec.csv").touch()

            with patch.dict(realtime_api.PROVIDER_DATA_DIRS, {"alpaca": data_dir}):
                paths = realtime_api.latest_provider_csv_paths("alpaca")

        self.assertEqual(
            [path.name for path in paths],
            [
                "2026-12-06_09-30-00_000001_10sec.csv",
                "2026-12-06_09-30-00_000001_1min.csv",
            ],
        )

    def test_reads_open_snapshots_and_normalizes_timestamps(self):
        with tempfile.TemporaryDirectory() as directory:
            csv_path = Path(directory) / "alpaca-data.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
                writer = csv.writer(csv_file)
                writer.writerow(["DateTime", "Symbol", "Open"])
                writer.writerow(["2026-12-04T09:31:00-05:00", "QNT", "53.78"])
                writer.writerow(["2026-12-04T14:30:00+00:00", "FRMI", "2.62"])
                writer.writerow(["2026-12-04T09:30:00-05:00", "SKIP", "--"])

            with patch.object(
                realtime_api,
                "load_ticker_names",
                return_value={"FRMI": "Fermi Inc.", "QNT": "Quanta Services"},
            ):
                rows = realtime_api.read_provider_rows(csv_path, "Open")

        self.assertEqual(
            rows,
            [
                {
                    "symbol": "FRMI",
                    "name": "Fermi Inc.",
                    "dateTime": "2026-12-04T09:30:00-05:00",
                    "open": 2.62,
                },
                {
                    "symbol": "QNT",
                    "name": "Quanta Services",
                    "dateTime": "2026-12-04T09:31:00-05:00",
                    "open": 53.78,
                },
            ],
        )

    def test_reads_robinhood_snapshots_in_live_and_mock_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            csv_path = Path(directory) / "mock-robinhood-data.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
                writer = csv.DictWriter(
                    csv_file,
                    fieldnames=[
                        "DateTime",
                        "Symbol",
                        "Price",
                        "Bid",
                        "Ask",
                        "PreviousClose",
                        "Change",
                        "ChangePercent",
                        "UpdatedAt",
                    ],
                )
                writer.writeheader()
                writer.writerow(
                    {
                        "DateTime": "2026-12-04T09:31:00-05:00",
                        "Symbol": "QNT",
                        "Price": "53.78",
                        "Bid": "53.77",
                        "Ask": "53.79",
                        "PreviousClose": "53.00",
                        "Change": "0.78",
                        "ChangePercent": "1.47",
                        "UpdatedAt": "2026-12-04T14:31:00+00:00",
                    }
                )

            with patch.object(
                realtime_api,
                "load_ticker_names",
                return_value={"QNT": "Quanta Services"},
            ):
                rows = realtime_api.read_provider_rows(
                    csv_path,
                    "Price",
                    provider="robinhood",
                )

        self.assertEqual(
            rows,
            [
                {
                    "symbol": "QNT",
                    "name": "Quanta Services",
                    "dateTime": "2026-12-04T09:31:00-05:00",
                    "price": 53.78,
                    "open": 53.78,
                    "lastPrice": 53.78,
                    "bid": 53.77,
                    "ask": 53.79,
                    "previousClose": 53.0,
                    "change": 0.78,
                    "changePercent": 1.47,
                    "updatedAt": "2026-12-04T14:31:00+00:00",
                }
            ],
        )


class ApiStartupTests(unittest.TestCase):
    def test_mock_api_starts_only_the_generated_mock_stream(self):
        server = Mock()
        server.serve_forever.side_effect = KeyboardInterrupt
        process = Mock()
        process.poll.return_value = None

        with (
            patch.object(realtime_api, "ThreadingHTTPServer", return_value=server),
            patch.object(realtime_api.subprocess, "Popen", return_value=process) as popen,
            patch.object(realtime_api.signal, "signal"),
            patch.object(realtime_api, "USE_MOCK_DATA", False),
            redirect_stdout(io.StringIO()),
        ):
            realtime_api.main(mock_mode=True)

        popen.assert_called_once_with(
            realtime_api.MOCK_STREAM_COMMAND,
            cwd=realtime_api.REPO_DIR,
        )
        process.terminate.assert_called_once_with()
        process.wait.assert_called_once_with(timeout=5)

    def test_api_starts_and_stops_all_provider_streams(self):
        server = Mock()
        server.serve_forever.side_effect = KeyboardInterrupt
        processes = [Mock() for _ in realtime_api.FETCH_SCRIPTS]
        processes[0].stdout = io.StringIO(
            f"{realtime_api.ROBINHOOD_PASSWORD_SUBMITTED}\n"
        )
        for process in processes:
            process.poll.return_value = None

        with (
            patch.object(realtime_api, "ThreadingHTTPServer", return_value=server),
            patch.object(
                realtime_api.subprocess,
                "Popen",
                side_effect=processes,
            ) as popen,
            patch.object(realtime_api.signal, "signal"),
            redirect_stdout(io.StringIO()),
        ):
            realtime_api.main()

        robinhood = next(
            script for script in realtime_api.FETCH_SCRIPTS
            if script[0] == "Robinhood"
        )
        expected_scripts = (
            robinhood,
            *(script for script in realtime_api.FETCH_SCRIPTS if script != robinhood),
        )
        self.assertEqual(
            [call.args[0] for call in popen.call_args_list],
            [command for _, command in expected_scripts],
        )
        self.assertTrue(all(call.kwargs["cwd"] == realtime_api.REPO_DIR for call in popen.call_args_list))
        for process in processes:
            process.terminate.assert_called_once_with()
            process.wait.assert_called_once_with(timeout=5)
        server.server_close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
