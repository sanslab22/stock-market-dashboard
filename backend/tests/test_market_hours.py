import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR / "scripts"))

import scrape_52_week_high as scraper


EASTERN = ZoneInfo("America/New_York")


class FixedDateTime(datetime):
    values: list[datetime] = []

    @classmethod
    def now(cls, tz=None):
        value = cls.values.pop(0)
        return value.astimezone(tz) if tz else value


class MarketHoursTests(unittest.TestCase):
    def test_market_hours_use_eastern_weekday_boundaries(self):
        self.assertTrue(
            scraper.is_market_open(datetime(2026, 12, 7, 9, 30, tzinfo=EASTERN))
        )
        self.assertTrue(
            scraper.is_market_open(datetime(2026, 12, 7, 15, 59, tzinfo=EASTERN))
        )
        self.assertFalse(
            scraper.is_market_open(datetime(2026, 12, 7, 16, 0, tzinfo=EASTERN))
        )
        self.assertFalse(
            scraper.is_market_open(datetime(2026, 12, 5, 12, 0, tzinfo=EASTERN))
        )

    def test_next_market_open_skips_weekend(self):
        saturday = datetime(2026, 12, 5, 12, 0, tzinfo=EASTERN)
        self.assertEqual(
            scraper.next_market_open(saturday),
            datetime(2026, 12, 7, 9, 30, tzinfo=EASTERN),
        )

    def test_fetch_does_not_start_after_close(self):
        FixedDateTime.values = [datetime(2026, 12, 7, 16, 0, tzinfo=EASTERN)]
        close = datetime(2026, 12, 7, 16, 0, tzinfo=EASTERN)
        with patch.object(scraper, "datetime", FixedDateTime), patch.object(
            scraper.yf, "screen"
        ) as screen:
            with self.assertRaisesRegex(RuntimeError, "Market closed"):
                scraper.fetch_quotes({"AAPL"}, close)
        screen.assert_not_called()

    def test_snapshot_is_discarded_if_fetch_finishes_at_close(self):
        FixedDateTime.values = [
            datetime(2026, 12, 7, 15, 59, 59, tzinfo=EASTERN),
            datetime(2026, 12, 7, 16, 0, tzinfo=EASTERN),
        ]
        with (
            patch.object(scraper, "datetime", FixedDateTime),
            patch.object(scraper, "fetch_quotes", return_value=({}, 1, set())),
            patch.object(scraper, "write_csv") as write_csv,
        ):
            with self.assertRaisesRegex(RuntimeError, "snapshot could be appended"):
                scraper.update_csv({"AAPL": "AAPL"}, Path("unused.csv"))
        write_csv.assert_not_called()


if __name__ == "__main__":
    unittest.main()
