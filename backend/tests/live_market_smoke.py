"""Run the scraper's live refresh loop with an isolated output file."""

import csv
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR / "scripts"))

import scrape_52_week_high as scraper

RUN_SECONDS = 60


class SessionClock(datetime):
    session_start: datetime
    real_start: float

    @classmethod
    def now(cls, tz=None):
        elapsed = time.monotonic() - cls.real_start
        current = cls.session_start + timedelta(seconds=elapsed)
        return current.astimezone(tz) if tz else current


def main() -> int:
    now = datetime.now(scraper.EASTERN)
    SessionClock.session_start = (
        scraper.next_market_open(now) + timedelta(minutes=30)
    )
    SessionClock.real_start = time.monotonic()
    deadline = SessionClock.real_start + RUN_SECONDS

    def bounded_sleep(seconds: float) -> None:
        if seconds < 1:
            time.sleep(seconds)
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise KeyboardInterrupt
        time.sleep(min(seconds, remaining))
        if time.monotonic() >= deadline:
            raise KeyboardInterrupt

    print(
        "Running scrape_52_week_high.py's live loop for about 1 minute with "
        "simulated weekday market hours. Output is temporary.",
        flush=True,
    )
    with tempfile.TemporaryDirectory(prefix="yfinance-live-smoke-") as temp_dir:
        output = Path(temp_dir) / "live-smoke.csv"
        arguments = [
            "scrape_52_week_high.py",
            "--tickers",
            str(BACKEND_DIR / "config" / "filterTicker.json"),
            "--output",
            str(output),
            "--interval",
            "10",
        ]
        with (
            patch.object(scraper, "datetime", SessionClock),
            patch.object(scraper, "pause", bounded_sleep),
            patch.object(sys, "argv", arguments),
        ):
            result = scraper.main()

        if output.exists():
            with output.open(newline="", encoding="utf-8-sig") as csv_file:
                snapshots = {
                    row["DateTime"] for row in csv.DictReader(csv_file)
                }
        else:
            snapshots = set()

    print(
        f"Live loop finished with {len(snapshots)} successful snapshot(s). "
        "The temporary CSV was removed.",
        flush=True,
    )
    return result if snapshots else 1


if __name__ == "__main__":
    raise SystemExit(main())
