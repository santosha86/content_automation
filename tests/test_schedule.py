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

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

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

    def test_edit_after_scheduling_warns_then_replaces_the_same_draft(self):
        tf.approve(self.folder, {"a-li"})
        tf.run(self.folder, schedule=True, only={"a-li"})                # POST, draft 51, scheduled
        f = self.folder / "posts.yaml"
        f.write_text(f.read_text().replace("LinkedIn Monday", "LinkedIn Monday, fixed typo"))
        with mock.patch("builtins.print") as out:
            self.assertEqual(tf.run(self.folder, schedule=True, only={"a-li"}), 1)
        self.assertIn("OLD text is still scheduled", out.call_args_list[0].args[0])
        self.assertEqual(len(self.calls), 1)                             # nothing sent without new approval
        tf.approve(self.folder, {"a-li"})
        tf.run(self.folder, schedule=True, only={"a-li"})
        (m, path, body) = self.calls[-1]
        self.assertEqual((m, path, len(self.calls)), ("PATCH", "/social-sets/7/drafts/51", 2))   # replaced, not duplicated
        self.assertEqual(body["platforms"]["linkedin"]["posts"][0]["text"], "LinkedIn Monday, fixed typo")
        self.assertEqual(body["publish_at"], "2026-12-14T16:00:00+03:00")

    def test_sending_changed_text_as_draft_removes_the_old_publish_time(self):
        tf.approve(self.folder, {"a-li"})
        tf.run(self.folder, schedule=True, only={"a-li"})
        f = self.folder / "posts.yaml"
        f.write_text(f.read_text().replace("LinkedIn Monday", "LinkedIn Monday, rewritten"))
        tf.run(self.folder, send=True, only={"a-li"})
        (m, path, body) = self.calls[-1]
        self.assertEqual((m, path), ("PATCH", "/social-sets/7/drafts/51"))
        self.assertIn("publish_at", body)
        self.assertIsNone(body["publish_at"])                            # back to a plain draft
        self.assertNotIn("scheduled_at", json.loads((self.tmp / "sent.json").read_text())["wk/a-li"])

    def test_a_draft_deleted_in_typefully_is_made_again(self):
        tf.run(self.folder, send=True, only={"a-li"})
        f = self.folder / "posts.yaml"
        f.write_text(f.read_text().replace("LinkedIn Monday", "LinkedIn Monday v2"))

        def gone(method, url, json=None, timeout=None, headers=None):
            self.calls.append((method, url.replace(tf.API, ""), json))
            if method == "PATCH":
                r = FakeResp(status=404); r.text = "not found"; return r
            return FakeResp({"id": 77, "private_url": "u"})

        with mock.patch.object(tf.requests, "request", gone):
            tf.run(self.folder, send=True, only={"a-li"})
        self.assertEqual([m for m, _, _ in self.calls], ["POST", "PATCH", "POST"])

    def test_now_is_never_used(self):
        tf.approve(self.folder, {"all"})
        tf.run(self.folder, schedule=True)
        self.assertTrue(self.bodies())
        for b in self.bodies() + self.bodies("PATCH"):
            self.assertNotIn(b["publish_at"], ("now", "next-free-slot"))
            self.assertGreater(datetime.fromisoformat(b["publish_at"]), self.now)


class Planner(Base):
    PICKS = [{"title": f"Topic {i}", "url": f"https://example.com/{i}", "angle": "A", "hook": "H", "why": "W"} for i in range(1, 8)]

    outline = None
    single = None

    def plan(self, days=7, picks=None):
        self.asked = []
        def fake_generate(title, hook="", summary="", url="", platforms=None):
            self.asked.append(list(platforms))
            return {"title": title, "linkedin": f"{title} on LinkedIn.\n\nSecond paragraph." if "linkedin" in platforms else "",
                    "twitter": [f"{title} tweet 1", f"{title} tweet 2"] if "twitter" in platforms else [],
                    "x_single": (self.single or f"{title}: one short point.") if "x_single" in platforms else ""}

        from test_carousel import OUTLINE
        with mock.patch.object(week, "CONTENT", self.tmp / "content"), \
                mock.patch.object(week.social, "generate", fake_generate), \
                mock.patch.object(week.carousel, "outline", self.outline or (lambda *a, **k: OUTLINE)):
            return week.build(days, start=date(2026, 12, 14), picks=self.PICKS if picks is None else picks, log=lambda *_: None)

    def test_a_week_follows_the_plan_days(self):
        folder = self.plan()
        plan = yaml.safe_load((folder / "posts.yaml").read_text())
        ids = [i["id"] for i in plan["items"]]
        # Mon-Thu: LinkedIn + X. Fri: X only. Sat: nothing. Sun: X only.
        self.assertEqual(ids, ["1214-li", "1214-x", "1214-xs", "1215-li", "1215-x", "1215-xs", "1216-li", "1216-x", "1216-xs",
                               "1217-li", "1217-x", "1217-xs", "1218-x", "1218-xs", "1220-x", "1220-xs"])
        times = tf.slot_times(plan)
        self.assertEqual(times["1214-li"].isoformat(), "2026-12-14T16:00:00+03:00")
        self.assertEqual(times["1218-x"].isoformat(), "2026-12-18T17:00:00+03:00")
        self.assertEqual(times["1218-xs"].isoformat(), "2026-12-18T10:00:00+03:00")     # short post: morning slot
        self.assertEqual(len({t for k, t in times.items() if k.startswith("1214-x")}), 2)  # never the same time
        self.assertEqual(self.asked[0], ["linkedin", "twitter", "x_single"])            # one model call per day
        self.assertEqual(plan["items"][0]["source"], "https://example.com/1")
        self.assertEqual(plan["items"][0]["posts"][0]["text"], "Topic 1 on LinkedIn.\n\nSecond paragraph.\n")
        self.assertEqual(len(plan["items"][1]["posts"]), 2)

    def no_carousel(self, *a, **k):
        raise ValueError("carousel switched off for this test")

    def test_planned_week_goes_through_check_approve_schedule(self):
        self.outline = self.no_carousel
        folder = self.plan(days=4)
        tf.run(folder, schedule=True)
        self.assertEqual(self.calls, [])                                  # planning approves nothing
        self.assertEqual(len(tf.approve(folder, {"all"})), 12)
        tf.run(folder, schedule=True)
        self.assertEqual(len(self.bodies()), 12)
        self.assertTrue(all(b["publish_at"] for b in self.bodies()))

    @unittest.skipUnless(week.carousel._chrome_bin(), "Chrome not found")
    def test_wednesday_gets_a_carousel_that_passes_the_checks_and_uploads(self):
        folder = self.plan()
        plan = yaml.safe_load((folder / "posts.yaml").read_text())
        li, x = (next(i for i in plan["items"] if i["id"] == k) for k in ("1216-li", "1216-x"))
        self.assertEqual(li["posts"][0]["media"], ["1216-carousel.pdf"])
        self.assertEqual([p.get("media") for p in x["posts"]],
                         [["1216-carousel-images/slide-0[1-4].png"], ["1216-carousel-images/slide-0[5-8].png"]])
        self.assertEqual(sum("media" in p for i in plan["items"] for p in i["posts"]), 3)   # only Wednesday
        self.assertEqual((tf.check(li, folder), tf.check(x, folder)), ([], []))
        puts = []
        with mock.patch.object(tf.requests, "put", lambda url, data=None, timeout=None: puts.append(len(data)) or FakeResp()), \
                mock.patch.object(tf.requests, "request", lambda m, url, json=None, timeout=None, headers=None: (
                    self.calls.append((m, url.replace(tf.API, ""), json)),
                    FakeResp({"media_id": f"m{len(self.calls)}", "upload_url": "https://s3/put", "status": "ready", "id": 9, "private_url": "u"}))[1]):
            tf.approve(folder, {"1216-li", "1216-x"})
            tf.run(folder, schedule=True)
        self.assertEqual(len(puts), 9)                                    # 1 PDF + 8 images
        drafts = [b for m, p, b in self.calls if m == "POST" and p.endswith("/drafts")]
        self.assertEqual(len(drafts[0]["platforms"]["linkedin"]["posts"][0]["media_ids"]), 1)
        self.assertEqual([len(p["media_ids"]) for p in drafts[1]["platforms"]["x"]["posts"]], [4, 4])

    def test_a_failed_carousel_leaves_the_day_as_text(self):
        self.outline = self.no_carousel
        plan = yaml.safe_load((self.plan() / "posts.yaml").read_text())
        self.assertEqual(len(plan["items"]), 16)
        self.assertFalse(any("media" in p for i in plan["items"] for p in i["posts"]))

    def test_timer_entry_plans_and_sends_plain_drafts_only(self):
        self.outline = self.no_carousel
        folder = self.plan(days=4)
        with mock.patch.object(week, "build", lambda days: folder):
            week.main(4, drafts=True)
            self.assertEqual(len(self.bodies()), 12)
            self.assertTrue(all("publish_at" not in b for b in self.bodies()))
            (self.tmp / "sent.json").unlink()
            with mock.patch.dict(os.environ, {"TYPEFULLY_API_KEY": ""}):
                week.main(4, drafts=True)                                # no key: plan is kept, no crash
            self.assertEqual(len(self.bodies()), 12)                     # and nothing more was sent

    def test_short_post_rules(self):
        self.outline = self.no_carousel
        self.single = "a" * 300                    # too long: planned, then blocked by the check
        folder = self.plan(days=1)
        item = next(i for i in yaml.safe_load((folder / "posts.yaml").read_text())["items"] if i["id"] == "1214-xs")
        self.assertTrue(tf.check(item, folder))
        shutil.rmtree(folder)
        self.single = "Topic 1 tweet 1"            # same as the thread opener: skipped
        ids = [i["id"] for i in yaml.safe_load((self.plan(days=1) / "posts.yaml").read_text())["items"]]
        self.assertEqual(ids, ["1214-li", "1214-x"])

    def test_short_post_can_be_switched_off(self):
        self.outline = self.no_carousel
        cfg = tf.schedule_cfg()
        del cfg["plan"]["x_single"]
        with mock.patch.object(week, "schedule_cfg", lambda: cfg):
            ids = [i["id"] for i in yaml.safe_load((self.plan(days=1) / "posts.yaml").read_text())["items"]]
        self.assertEqual(ids, ["1214-li", "1214-x"])
        self.assertEqual(self.asked[0], ["linkedin", "twitter"])

    def test_planning_the_same_week_twice_is_refused(self):
        self.outline = self.no_carousel
        self.plan(days=2)
        with self.assertRaisesRegex(RuntimeError, "already planned"):
            self.plan(days=2)

    def test_fewer_topics_than_days_and_no_topics(self):
        folder = self.plan(picks=self.PICKS[:2])
        self.assertEqual(len(yaml.safe_load((folder / "posts.yaml").read_text())["items"]), 6)
        shutil.rmtree(folder)
        with self.assertRaisesRegex(RuntimeError, "Nothing planned"):
            self.plan(picks=[])


if __name__ == "__main__":
    unittest.main()
