"""Run: python -m unittest tests.test_typefully   (no network, no API key needed)"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import typefully as tf

WEEK = Path(__file__).resolve().parent.parent / "content" / "week-01"


class FakeResp:
    def __init__(self, data=None, status=200):
        self._d, self.status_code, self.ok, self.text = data or {}, status, status < 400, ""

    def json(self):
        return self._d


class Checks(unittest.TestCase):
    def item(self, text, platform="x", media=None):
        return {"id": "t", "platform": platform, "posts": [{"text": text, "media": media or []}]}

    def test_confirm_marker_blocks(self):
        self.assertTrue(tf.check(self.item("16 years. [CONFIRM]"), WEEK))

    def test_x_length_blocks(self):
        self.assertTrue(tf.check(self.item("a" * 281), WEEK))
        self.assertEqual(tf.check(self.item("a" * 280), WEEK), [])

    def test_blocked_name_from_env(self):
        with mock.patch.dict(os.environ, {"BRAND_BLOCKED_TERMS": "Acme Mining, Bob"}):
            self.assertTrue(tf.check(self.item("I work at ACME MINING."), WEEK))
            self.assertEqual(tf.check(self.item("I work in mining."), WEEK), [])

    def test_hype_word_blocks(self):
        self.assertTrue(tf.check(self.item("This is a game-changer."), WEEK))

    def test_media_rules(self):
        imgs = "carousel-1-rag-vs-finetuning-images/*.png"
        self.assertTrue(tf.check(self.item("8 images", media=[imgs]), WEEK))          # > 4 on X
        self.assertTrue(tf.check(self.item("pdf on x", media=["carousel-1-rag-vs-finetuning.pdf"]), WEEK))
        self.assertTrue(tf.check(self.item("x", media=["nope.png"]), WEEK))           # missing
        self.assertEqual(tf.check(self.item("ok", "linkedin", ["carousel-1-rag-vs-finetuning.pdf"]), WEEK), [])

    def test_media_outside_the_week_folder(self):
        import tempfile as _t
        d = Path(_t.mkdtemp())
        (d / "wk").mkdir(); (d / "videos" / "a").mkdir(parents=True); (d / "videos" / "a" / "video.mp4").write_bytes(b"x")
        self.assertEqual(tf.check(self.item("video", "linkedin", ["../videos/a/video.mp4"]), d / "wk"), [])
        self.assertTrue(tf.check(self.item("video", "linkedin", ["../videos/a/missing.mp4"]), d / "wk"))

    def test_week_01_only_confirm_items_blocked(self):
        import yaml
        items = yaml.safe_load((WEEK / "posts.yaml").read_text())["items"]
        self.assertEqual(len(items), 20)
        blocked = {i["id"]: tf.check(i, WEEK) for i in items if tf.check(i, WEEK)}
        self.assertEqual(set(blocked), {"mon-li-intro", "mon-x-intro", "fri-x-7", "sat-x-8"})
        for reasons in blocked.values():
            self.assertTrue(all("[CONFIRM]" in r for r in reasons))


class Send(unittest.TestCase):
    def setUp(self):
        self.calls, self.puts = [], []
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = {"TYPEFULLY_API_KEY": "k", "TYPEFULLY_SOCIAL_SET_ID": "7"}

        def request(method, url, json=None, timeout=None, headers=None):
            self.calls.append((method, url.replace(tf.API, ""), json, headers))
            if url.endswith("/media/upload"):
                return FakeResp({"media_id": f"m-{json['file_name']}", "upload_url": "https://s3/put"})
            if "/media/" in url:
                return FakeResp({"status": "ready"})
            return FakeResp({"id": 99, "private_url": "https://typefully.com/?d=99", "status": "draft"}, 201)

        def put(url, data=None, timeout=None, **kw):
            self.puts.append((url, len(data), kw))
            return FakeResp(status=200)

        for p in (mock.patch.dict(os.environ, env), mock.patch.object(tf.requests, "request", request),
                  mock.patch.object(tf.requests, "put", put),
                  mock.patch.object(tf, "SENT_FILE", Path(self.tmp.name) / "sent.json")):
            p.start()
            self.addCleanup(p.stop)

    def drafts(self):
        return [c for c in self.calls if c[0] == "POST" and c[1].endswith("/drafts")]

    def test_check_only_sends_nothing(self):
        tf.run(WEEK, send=False)
        self.assertEqual(self.calls, [])

    def test_never_schedules_or_publishes(self):
        tf.run(WEEK, send=True)
        self.assertEqual(len(self.drafts()), 16)                       # 20 items, 4 need [CONFIRM]
        for _, path, body, headers in self.drafts():
            self.assertEqual(path, "/social-sets/7/drafts")
            self.assertEqual(headers, {"Authorization": "Bearer k"})
            self.assertNotIn("publish_at", body)
            self.assertNotIn("share", body)
        self.assertFalse([c for c in self.calls if c[0] in ("PATCH", "DELETE")])

    def test_x_carousel_is_two_posts_of_four_images(self):
        tf.run(WEEK, send=True, only={"tue-x-carousel-1"})
        (_, _, body, _), = self.drafts()
        posts = body["platforms"]["x"]["posts"]
        self.assertEqual([len(p["media_ids"]) for p in posts], [4, 4])
        self.assertEqual(posts[0]["media_ids"][0], "m-slide-01.png")
        self.assertEqual(posts[1]["media_ids"][3], "m-slide-08.png")
        self.assertTrue(all(kw == {} for _, _, kw in self.puts))        # bare PUT, no headers

    def test_linkedin_carousel_attaches_pdf(self):
        tf.run(WEEK, send=True, only={"tue-li-carousel-1"})
        (_, _, body, _), = self.drafts()
        self.assertEqual(body["platforms"]["linkedin"]["posts"][0]["media_ids"], ["m-carousel-1-rag-vs-finetuning.pdf"])
        self.assertIn("RAG or fine-tuning? Wrong question.", body["draft_title"])

    def test_list_reads_only(self):
        with mock.patch.object(tf.requests, "request", return_value=FakeResp({"results": [
                {"status": "published", "published_at": "2026-12-14T06:00:00Z", "preview": "Most AI projects",
                 "x_published_url": "https://x.com/u/status/1"}]})) as req, mock.patch("builtins.print") as out:
            tf.show_typefully("published")
        method, url = req.call_args[0]
        self.assertEqual((method, url), ("GET", tf.API + "/social-sets/7/drafts?limit=50&order_by=-updated_at&status=published"))
        self.assertIn("https://x.com/u/status/1", out.call_args[0][0])

    def test_second_run_does_not_duplicate(self):
        tf.run(WEEK, send=True, only={"mon-x-1"})
        tf.run(WEEK, send=True, only={"mon-x-1"})
        self.assertEqual(len(self.drafts()), 1)


if __name__ == "__main__":
    unittest.main()
