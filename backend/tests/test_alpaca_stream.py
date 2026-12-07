import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT_DIR))

import backend.scripts.alpaca_stream as alpaca_stream
import backend.scripts.finnhub_stream as finnhub_stream


class AlpacaTickerTests(unittest.TestCase):
    def test_streams_resolve_config_data_and_env_from_repository(self):
        backend_dir = ROOT_DIR / "backend"
        self.assertEqual(
            alpaca_stream.TICKER_FILE,
            backend_dir / "config" / "filterTicker.json",
        )
        self.assertEqual(alpaca_stream.DATA_DIR, backend_dir / "data" / "alpaca")
        self.assertEqual(alpaca_stream.ENV_FILE, ROOT_DIR / ".env")
        self.assertEqual(
            finnhub_stream.TICKER_FILE,
            backend_dir / "config" / "filterTicker.json",
        )
        self.assertEqual(finnhub_stream.DATA_DIR, backend_dir / "data" / "finnhub")
        self.assertEqual(finnhub_stream.ENV_FILE, ROOT_DIR / ".env")

    def test_load_tickers_keeps_only_the_first_30_in_config_order(self):
        configured_tickers = [f"TICK{i:02}" for i in range(35)]
        with tempfile.TemporaryDirectory() as directory:
            ticker_file = Path(directory) / "tickers.json"
            ticker_file.write_text(
                json.dumps({"symbols": configured_tickers}),
                encoding="utf-8",
            )

            with patch.object(alpaca_stream, "TICKER_FILE", ticker_file):
                tickers = alpaca_stream.load_tickers()

        self.assertEqual(tickers, configured_tickers[:30])


if __name__ == "__main__":
    unittest.main()
