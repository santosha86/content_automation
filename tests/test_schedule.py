"""Approve once, then schedule. Run: python -m unittest tests.test_schedule   (no network)"""
import json
import os
import shutil
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

import yaml

from pipeline import typefully as tf
from pipeline import week

RIYADH = ZoneInfo("Asia/Riyadh")
WEEK01 = Path(__file__).resolve().parent.parent / "content" / "week-01"
PLAN = """week: t
start: 2026-12-14
items:
  - {id: a-li, day: Mon, platform: linkedin, posts: [{text: "LinkedIn Monday"}]}
  - {id: a-x1, day: Mon, platform: x, posts: [{text: "X Monday first"}]}
  - {id: a-x2, day: Mon, platform: x, posts: [{text: "X Monday second"}]}
  - {id: a-x3, day: Mon, platform: x, posts: [{text: "X Monday third, no slot left"}]}
  - {id: b-li, date: 2026-12-16, platform: linkedin, posts: [{text: "LinkedIn Wednesday"}]}
  - {id: c-x, platform: x, at: "2026-12-17 08:30", posts: [{text: "X at a fixed time"}]}
  - {id: d-li, day: Tue, platform: linkedin, posts: [{text: "Needs a look. [CONFIRM]"}]}
"""


class FakeResp:
    def __init__(self, data=None, status=200):
        self._d, self.status_code, self.ok, self.text = data or {}, status, status < 400, ""

    def json(self):
        return self._d


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.folder = self.tmp / "wk"
        self.folder.mkdir()
        (self.folder / "posts.yaml").write_text(PLAN)
        self.calls = []

        def request(method, url, json=None, timeout=None, headers=None):
            self.calls.append((method, url.replace(tf.API, ""), json))
            return FakeResp({"id": 50 + len(self.calls), "private_url": "https://typefully.com/?d=1"})

        self.now = datetime(2026, 12, 13, 9, 0, tzinfo=RIYADH)       # Sunday before the week
        for p in (mock.patch.dict(os.environ, {"TYPEFULLY_API_KEY": "k", "TYPEFULLY_SOCIAL_SET_ID": "7"}),
                  mock.patch.object(tf.requests, "request", request),
                  mock.patch.object(tf, "SENT_FILE", self.tmp / "sent.json"),
                  mock.patch.object(tf, "_now", lambda: self.now),
                  mock.patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)

    def bodies(self, method="POST"):
        return [b for m, _, b in self.calls if m == method]


class Times(Base):
    def test_slots_follow_the_schedule_file(self):
        t = tf.slot_times(yaml.safe_load(PLAN))
        f = lambda k: t[k] and t[k].isoformat()
        self.assertEqual(f("a-li"), "2026-12-14T16:00:00+03:00")
        self.assertEqual((f("a-x1"), f("a-x2"), f("a-x3")), ("2026-12-14T10:00:00+03:00", "2026-12-14T17:00:00+03:00", None))
        self.assertEqual(f("b-li"), "2026-12-16T16:00:00+03:00")
        self.assertEqual(f("c-x"), "2026-12-17T08:30:00+03:00")

    def test_every_week_01_item_has_a_time(self):
        plan = yaml.safe_load((WEEK01 / "posts.yaml").read_text())
        times = tf.slot_times(plan)
        self.assertEqual(len(times), 20)
        self.assertTrue(all(times.values()))
        li = sorted(t for i, t in times.items() if "-li-" in i)
        self.assertEqual(len({t.date() for t in li}), len(li))           # never 2 LinkedIn posts on one day


class Approval(Base):
    def test_nothing_is_scheduled_without_approval(self):
        tf.run(self.folder, schedule=True)
        self.assertEqual(self.calls, [])

    def test_send_alone_never_sets_a_time_even_when_approved(self):
        tf.approve(self.folder, {"all"})
        tf.run(self.folder, send=True)
        self.assertTrue(self.bodies())
        self.assertTrue(all("publish_at" not in b for b in self.bodies()))

    def test_approve_all_skips_blocked_posts(self):
        done = tf.approve(self.folder, {"all"})
        self.assertNotIn("d-li", done)
        self.assertEqual(len(done), 6)

    def test_only_approved_items_get_their_time(self):
        self.assertEqual(tf.approve(self.folder, {"a-li", "c-x"}), ["a-li", "c-x"])
        tf.run(self.folder, schedule=True)
        self.assertEqual([(b["platforms"].keys().__iter__().__next__(), b["publish_at"]) for b in self.bodies()],
                         [("linkedin", "2026-12-14T16:00:00+03:00"), ("x", "2026-12-17T08:30:00+03:00")])

    def test_editing_a_post_cancels_its_approval(self):
        tf.approve(self.folder, {"a-li"})
        f = self.folder / "posts.yaml"
        f.write_text(f.read_text().replace("LinkedIn Monday", "LinkedIn Monday, edited by someone"))
        tf.run(self.folder, schedule=True)
        self.assertEqual(self.calls, [])

    def test_no_slot_and_past_times_are_blocked(self):
        tf.approve(self.folder, {"all"})
        self.now = datetime(2026, 12, 14, 12, 0, tzinfo=RIYADH)          # Monday noon: 10:00 has passed
        tf.run(self.folder, schedule=True)
        times = [b["publish_at"] for b in self.bodies()]
        self.assertNotIn("2026-12-14T10:00:00+03:00", times)             # a-x1: time has passed
        self.assertEqual(len(times), 4)                                  # a-li, a-x2, b-li, c-x; a-x3 has no slot
        self.assertTrue(all(datetime.fromisoformat(t) > self.now for t in times))

    def test_an_existing_draft_is_updated_not_duplicated(self):
        tf.run(self.folder, send=True, only={"a-li"})                    # draft first
        tf.approve(self.folder, {"a-li"})
        tf.run(self.folder, schedule=True, only={"a-li"})
        tf.run(self.folder, schedule=True, only={"a-li"})                # again: nothing new
        self.assertEqual([(m, p) for m, p, _ in self.calls],
                         [("POST", "/social-sets/7/drafts"), ("PATCH", "/social-sets/7/drafts/51")])
        self.assertEqual(self.bodies("PATCH"), [{"publish_at": "2026-12-14T16:00:00+03:00"}])

    def test_now_is_never_used(self):
        tf.approve(self.folder, {"all"})
        tf.run(self.folder, schedule=True)
        self.assertTrue(self.bodies())
        for b in self.bodies() + self.bodies("PATCH"):
            self.assertNotIn(b["publish_at"], ("now", "next-free-slot"))
            self.assertGreater(datetime.fromisoformat(b["publish_at"]), self.now)


class Planner(Base):
    PICKS = [{"title": f"Topic {i}", "url": f"https://example.com/{i}", "angle": "A", "hook": "H", "why": "W"} for i in range(1, 8)]

    def plan(self, days=7, picks=None):
        def fake_generate(title, hook="", summary="", url="", platforms=None):
            return {"title": title, "linkedin": f"{title} on LinkedIn.\n\nSecond paragraph." if "linkedin" in platforms else "",
                    "twitter": [f"{title} tweet 1", f"{title} tweet 2"] if "twitter" in platforms else []}

        with mock.patch.object(week, "CONTENT", self.tmp / "content"), \
                mock.patch.object(week.social, "generate", fake_generate):
            return week.build(days, start=date(2026, 12, 14), picks=self.PICKS if picks is None else picks, log=lambda *_: None)

    def test_a_week_follows_the_plan_days(self):
        folder = self.plan()
        plan = yaml.safe_load((folder / "posts.yaml").read_text())
        ids = [i["id"] for i in plan["items"]]
        # Mon-Thu: LinkedIn + X. Fri: X only. Sat: nothing. Sun: X only.
        self.assertEqual(ids, ["1214-li", "1214-x", "1215-li", "1215-x", "1216-li", "1216-x", "1217-li", "1217-x", "1218-x", "1220-x"])
        times = tf.slot_times(plan)
        self.assertEqual(times["1214-li"].isoformat(), "2026-12-14T16:00:00+03:00")
        self.assertEqual(times["1218-x"].isoformat(), "2026-12-18T17:00:00+03:00")
        self.assertEqual(plan["items"][0]["source"], "https://example.com/1")
        self.assertEqual(plan["items"][0]["posts"][0]["text"], "Topic 1 on LinkedIn.\n\nSecond paragraph.\n")
        self.assertEqual(len(plan["items"][1]["posts"]), 2)

    def test_planned_week_goes_through_check_approve_schedule(self):
        folder = self.plan(days=4)
        tf.run(folder, schedule=True)
        self.assertEqual(self.calls, [])                                  # planning approves nothing
        self.assertEqual(len(tf.approve(folder, {"all"})), 8)
        tf.run(folder, schedule=True)
        self.assertEqual(len(self.bodies()), 8)
        self.assertTrue(all(b["publish_at"] for b in self.bodies()))

    def test_fewer_topics_than_days_and_no_topics(self):
        folder = self.plan(picks=self.PICKS[:2])
        self.assertEqual(len(yaml.safe_load((folder / "posts.yaml").read_text())["items"]), 4)
        with self.assertRaises(RuntimeError):
            self.plan(picks=[])


if __name__ == "__main__":
    unittest.main()
