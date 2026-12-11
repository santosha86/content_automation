"""Run: python -m unittest tests.test_brief   (no network, model is stubbed)"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import brief

CANDS = [
    {"source": "Hacker News", "title": 'Anthropic ships "Skills" for agents', "summary": "400 points", "url": "https://example.com/a", "heat": 80},
    {"source": "TechCrunch AI", "title": "Startup raises $50M", "summary": "Funding", "url": "https://example.com/b"},
    {"source": "Reddit", "title": "Self-hosting a 70B model on two GPUs", "summary": "LocalLLaMA", "url": "https://example.com/c", "heat": 55},
]
PICKS = {"picks": [
    {"index": 0, "series": "Architect's Take", "format": "thread", "angle": "A", "hook": "H", "why": "W",
     "title": "INVENTED TITLE", "url": "https://invented.example"},
    {"index": 0, "series": "Build Log", "format": "text", "angle": "dup", "hook": "", "why": ""},      # duplicate
    {"index": 9, "series": "Build Log", "format": "text", "angle": "bad", "hook": "", "why": ""},      # not in list
    {"index": "x"},                                                                                    # garbage
    {"index": 2, "series": "Not A Series", "format": "video", "angle": "A2", "hook": "H2", "why": "W2"},
]}


class Brief(unittest.TestCase):
    def test_picks_use_source_titles_and_links_and_drop_bad_rows(self):
        with mock.patch.object(brief, "llm_json", return_value=PICKS) as llm:
            b = brief.build(5, CANDS)
        self.assertEqual([(p["title"], p["url"]) for p in b["picks"]],
                         [(CANDS[0]["title"], "https://example.com/a"), (CANDS[2]["title"], "https://example.com/c")])
        self.assertEqual((b["picks"][1]["series"], b["picks"][1]["format"]), ("Architect's Take", "text"))
        self.assertEqual(b["considered"], 3)
        prompt = llm.call_args[0][0]
        self.assertIn("no employer", prompt)                  # brand guardrails are in the prompt
        self.assertIn("2. [Reddit] Self-hosting", prompt)

    def test_n_limits_the_picks(self):
        with mock.patch.object(brief, "llm_json", return_value=PICKS):
            self.assertEqual(len(brief.build(1, CANDS)["picks"]), 1)

    def test_model_garbage_gives_an_empty_brief_not_a_crash(self):
        for bad in ([], {}, {"picks": None}, {"picks": ["x"]}):
            with mock.patch.object(brief, "llm_json", return_value=bad):
                try:
                    self.assertEqual(brief.build(5, CANDS)["picks"], [])
                except TypeError:
                    self.fail(f"crashed on {bad!r}")

    def test_political_stories_never_reach_the_model(self):
        cands = CANDS + [
            {"source": "HN", "title": "US govt/labs plotting to kill open-weight AI models?", "url": "u1"},
            {"source": "HN", "title": "Senate bill would ban open models", "url": "u2"},
            {"source": "HN", "title": "OpenAI sued over training data", "url": "u3"},
            {"source": "HN", "title": "EU AI Act: what changes in 2027", "url": "u4"},
        ]
        with mock.patch.object(brief, "llm_json", return_value={"picks": []}) as llm:
            b = brief.build(5, cands)
        prompt = llm.call_args[0][0]
        for t in ("plotting to kill", "Senate bill", "sued over", "EU AI Act"):
            self.assertNotIn(t, prompt)
        self.assertEqual(b["considered"], 3)
        self.assertIn("governments, laws, regulation", prompt)

    def test_policy_filter_keeps_brand_topics(self):
        keep = ["Sovereign AI stack in 5 layers", "Self-hosting a 70B model", "Billion-token context windows",
                "Banana-shaped GPU cluster", "Data governance for RAG", "Anthropic ships Skills for agents",
                "Audit trails for LLM calls"]
        drop = ["Trump signs AI order", "White House meets AI labs", "Judge blocks model release",
                "New export controls on GPUs", "Regulators probe AI chatbots"]
        self.assertEqual([t for t in keep if brief.is_political({"title": t})], [])
        self.assertEqual([t for t in drop if not brief.is_political({"title": t})], [])

    def test_all_political_is_a_clear_error(self):
        with self.assertRaisesRegex(RuntimeError, "politics"):
            brief.build(5, [{"title": "Congress debates AI", "url": "u"}])

    def test_no_stories_is_a_clear_error(self):
        with self.assertRaises(RuntimeError):
            brief.build(5, [])

    def test_run_writes_markdown_and_json(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(brief, "BRIEF_DIR", Path(d)), \
                mock.patch.object(brief, "llm_json", return_value=PICKS):
            path = brief.run(5, CANDS)
            md = path.read_text()
            data = json.loads(path.with_suffix(".json").read_text())
        self.assertEqual(len(data["picks"]), 2)
        self.assertIn("https://example.com/a", md)
        self.assertNotIn("invented", md.lower())
        self.assertIn("make social TOPIC=\"Anthropic ships 'Skills' for agents\"", md)


if __name__ == "__main__":
    unittest.main()
