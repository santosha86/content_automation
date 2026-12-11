"""Run: python -m unittest tests.test_learn   (no network)"""
import importlib.util
import os
import plistlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import learn
from pipeline import typefully as tf

ROOT = Path(__file__).resolve().parent.parent
FIELDS = learn.cfg()["fields"]


def post(day, hour_utc, impressions, text="p", **extra):
    return {"text": text, "published_at": f"2026-12-{day:02d}T{hour_utc:02d}:00:00Z", "url": f"https://x.com/u/status/{day}{hour_utc}",
            "impressions": impressions, "engagements": impressions // 20, **extra}


class Normalise(unittest.TestCase):
    def test_flat_and_nested_shapes_and_other_names(self):
        a = learn.normalise(post(14, 14, 1000), "x", FIELDS)
        b = learn.normalise({"preview": "hi", "created_at": "2026-12-14T14:00:00Z",
                             "metrics": {"views": 500, "engagement": 20, "retweets": 3, "saves": 1}}, "x", FIELDS)
        self.assertEqual((a["impressions"], a["engagements"], a["text"]), (1000, 50, "p"))
        self.assertEqual((b["impressions"], b["engagements"], b["reposts"], b["bookmarks"], b["text"]), (500, 20, 3, 1, "hi"))

    def test_unknown_shape_gives_none_not_a_crash(self):
        r = learn.normalise({"foo": 1, "impressions": "n/a"}, "x", FIELDS)
        self.assertIsNone(r["impressions"])
        self.assertIn("No posts with numbers yet", learn.report([r], "Asia/Riyadh"))


class Report(unittest.TestCase):
    def rows(self, raw):
        return [learn.normalise(r, "x", FIELDS) for r in raw]

    def test_best_and_weakest_slot_need_enough_posts(self):
        # 17:00 Riyadh = 14:00 UTC on Mon 14, 21, 28 Dec; 10:00 Riyadh = 07:00 UTC
        strong = [post(d, 14, 3000 + d, text=f"strong {d}") for d in (14, 21, 28)]
        weak = [post(d, 7, 400 + d, text=f"weak {d}") for d in (14, 21, 28)]
        text = learn.report(self.rows(strong + weak), "Asia/Riyadh")
        self.assertIn("Best time so far: Mon 17:00", text)
        self.assertIn("Weakest: Mon 10:00", text)
        self.assertIn("Posts with numbers: 6", text)
        self.assertIn("Engagement rate: 5.0%", text)
        self.assertLess(text.index("strong 28"), text.index("weak 14"))
        few = learn.report(self.rows(strong + weak[:2]), "Asia/Riyadh")
        self.assertIn("Not enough posts per time slot", few)
        self.assertNotIn("Best time so far", few)

    def test_empty(self):
        self.assertIn("No posts found", learn.report([], "Asia/Riyadh"))


class Fetch(unittest.TestCase):
    def test_run_reads_both_platforms_and_only_reads(self):
        calls = []

        def fake_call(method, path, body=None):
            calls.append((method, path))
            return {"results": [post(14, 14, 1000)]} if "/x/" in path else [post(14, 13, 700)]

        with tempfile.TemporaryDirectory() as d, mock.patch.object(learn, "OUT", Path(d)), \
                mock.patch.object(tf, "social_set_id", lambda: "7"), mock.patch.object(tf, "_call", fake_call):
            text = learn.run()
            self.assertEqual(len(list(Path(d).glob("*.md"))), 1)
        self.assertEqual(calls, [("GET", "/social-sets/7/analytics/x/posts"), ("GET", "/social-sets/7/analytics/linkedin/posts")])
        self.assertIn("## linkedin", text)
        self.assertIn("## x", text)

    def test_probe_reports_an_api_error_and_unmapped_fields(self):
        def fake_call(method, path, body=None):
            if "/x/" in path:
                raise RuntimeError("Typefully GET ...: HTTP 422 start_date is required")
            return {"results": [{"body": "t", "reach": 5}]}

        with tempfile.TemporaryDirectory() as d, mock.patch.object(learn, "ROOT", Path(d)), \
                mock.patch.object(learn, "cfg", lambda: yaml_cfg()), \
                mock.patch.object(tf, "social_set_id", lambda: "7"), mock.patch.object(tf, "_call", fake_call), \
                mock.patch("builtins.print") as out:
            learn.probe()
        said = " ".join(str(c.args[0]) for c in out.call_args_list)
        self.assertIn("start_date is required", said)
        self.assertIn("Not mapped yet", said)
        self.assertIn("'body', 'reach'", said)

    def test_query_from_the_settings_file_is_sent(self):
        with mock.patch.object(tf, "social_set_id", lambda: "7"), mock.patch.object(tf, "_call", return_value=[]) as call:
            learn.fetch("x", {"query": {"start_date": "2026-12-01"}})
        self.assertEqual(call.call_args[0][1], "/social-sets/7/analytics/x/posts?start_date=2026-12-01")


def yaml_cfg():
    import yaml
    return yaml.safe_load((ROOT / "config" / "analytics.yaml").read_text())


class MacTimer(unittest.TestCase):
    def test_plist_is_valid_and_only_plans_and_drafts(self):
        spec = importlib.util.spec_from_file_location("mac_timer", ROOT / "scripts" / "mac_timer.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        p = plistlib.loads(plistlib.dumps(mod.plist("/usr/bin/python3")))
        self.assertEqual(p["ProgramArguments"], ["/usr/bin/python3", "-m", "pipeline.week", "--drafts"])
        self.assertEqual(p["StartCalendarInterval"], {"Weekday": 6, "Hour": 8, "Minute": 0})
        self.assertEqual(p["WorkingDirectory"], str(ROOT))
        self.assertFalse({"--approve", "--schedule"} & set(p["ProgramArguments"]))


if __name__ == "__main__":
    unittest.main()
