import csv
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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


if __name__ == "__main__":
    unittest.main()
