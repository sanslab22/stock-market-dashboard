import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT_DIR))

import alpaca_stream


class AlpacaTickerTests(unittest.TestCase):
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
