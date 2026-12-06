import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR / "scripts"))

import stream_mock_data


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


if __name__ == "__main__":
    unittest.main()
