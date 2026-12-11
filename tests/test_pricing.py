"""Model names and prices. Run: python -m unittest tests.test_pricing   (no network)"""
import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
PRICES = yaml.safe_load((ROOT / "config" / "pricing.yaml").read_text())["llm"]


class Prices(unittest.TestCase):
    def test_current_models_match_anthropic_docs_of_11_dec_2026(self):
        self.assertEqual(PRICES["claude-opus-5-5"], {"input": 4.00, "output": 20.00})
        self.assertEqual(PRICES["claude-sonnet-5-5"], {"input": 2.00, "output": 10.00})
        self.assertEqual(PRICES["claude-haiku-5-5"], {"input": 0.10, "output": 0.50})
        self.assertEqual(PRICES["claude-sonnet-5"], {"input": 2.00, "output": 10.00})

    def test_every_anthropic_model_the_code_can_use_has_a_price(self):
        """Defaults in code, the .env template and the reply extension. An unpriced model
        shows as 'unpriced' on the dashboard, so a missing row hides real cost."""
        names = set(re.findall(r"^LLM_MODEL=(\S+)", (ROOT / ".env.example").read_text(), re.M))
        for f in ("pipeline/util.py", "pipeline/reviewer.py", "engagement/sidepanel.js"):
            names |= set(re.findall(r"[\"'](claude-[a-z]+-[0-9-]+)[\"']", (ROOT / f).read_text()))
        self.assertIn("claude-sonnet-5-5", names)
        self.assertEqual(sorted(n for n in names if n not in PRICES), [])

    def test_dashboard_prices_a_5_5_record(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_social_dashboard import ServerRoute
        ServerRoute.setUpClass()
        price = ServerRoute.server._price_record
        pricing = {"llm": PRICES}
        cost, priced = price({"kind": "llm", "provider": "anthropic", "model": "claude-sonnet-5-5",
                              "input_tokens": 1_000_000, "output_tokens": 100_000}, pricing)
        self.assertTrue(priced)
        self.assertAlmostEqual(cost, 3.00)                     # 2.00 + 0.1 x 10.00
        self.assertEqual(price({"kind": "llm", "model": "claude-unknown-9"}, pricing), (None, False))


if __name__ == "__main__":
    unittest.main()
