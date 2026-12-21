"""Tests for the voice-video worker: alignment, props, fallback, and the contentos status flow.
No network, no database, no Node: those parts are faked."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import motion, timing, video_worker
from pipeline.util import media_duration

BEATS = [
    {"say": "Most teams pick fine tuning on day one and regret it", "title": "Most teams pick wrong", "bullets": []},
    {"say": "Start with retrieval because your data stays fresh and it is cheap to change",
     "title": "Start with retrieval", "bullets": ["Fresh data", "Cheap to change"]},
    {"say": "Tune only for style not facts follow for the next one", "title": "Tune for style", "bullets": []},
]


def spoken(texts, gap=0.4, step=0.25):
    words, t = [], 0.2
    for text in texts:
        for w in text.split():
            words.append({"w": w, "start": round(t, 3), "end": round(t + 0.2, 3)})
            t += step
        t += gap
    return words


def first_time(words, token):
    return next(w["start"] for w in words if w["w"].lower().strip(".,") == token)


class Align(unittest.TestCase):
    def test_exact_reading(self):
        words = spoken(b["say"] for b in BEATS)
        r = timing.align(BEATS, words, 12.0)
        self.assertEqual(r["unaligned"], [])
        self.assertEqual(r["beats"][0]["start"], 0.0)
        self.assertEqual(r["beats"][1]["start"], first_time(words, "start"))
        self.assertEqual(r["beats"][2]["start"], first_time(words, "tune"))
        self.assertEqual(r["beats"][-1]["end"], 12.0)
        for a, b in zip(r["beats"], r["beats"][1:]):
            self.assertEqual(a["end"], b["start"])

    def test_skipped_and_added_words(self):
        said = ["Most teams pick fine tuning on day one and regret it",
                "So start with retrieval your data stays fresh and it is cheap to change",   # added "So", skipped "because"
                "Tune only for style, not facts. Follow for the next one."]
        words = spoken(said)
        r = timing.align(BEATS, words, 12.0)
        self.assertEqual(r["unaligned"], [])
        self.assertEqual(r["beats"][1]["start"], first_time(words, "start"))
        self.assertEqual(r["beats"][2]["start"], first_time(words, "tune"))

    def test_beat_not_read_gets_word_share(self):
        words = spoken([BEATS[0]["say"], "something else entirely was said here instead", BEATS[2]["say"]])
        r = timing.align(BEATS, words, 12.0)
        self.assertEqual(r["unaligned"], [1])
        b = r["beats"]
        self.assertTrue(b[0]["start"] < b[1]["start"] < b[2]["start"])
        self.assertEqual(b[2]["start"], first_time(words, "tune"))

    def test_bullets_appear_when_spoken(self):
        words = spoken(b["say"] for b in BEATS)
        r = timing.align(BEATS, words, 12.0)
        at = r["beats"][1]["bullets_at"]
        self.assertEqual(at[0], first_time(words, "fresh"))
        self.assertEqual(at[1], first_time(words, "cheap"))


class Props(unittest.TestCase):
    def test_shape(self):
        words = spoken(b["say"] for b in BEATS)
        t = {"duration": 12.0, "words": words, **timing.align(BEATS, words, 12.0)}
        p = motion.build_props({"title": "T", "series": "Build Log", "beats": BEATS}, t, "voice.m4a")
        self.assertEqual(set(p), {"title", "series", "handle", "byline", "endCard", "endCardSeconds",
                                  "loop", "audioSrc", "duration", "beats", "words"})
        self.assertEqual(p["audioSrc"], "voice.m4a")
        self.assertEqual(len(p["beats"]), 3)
        self.assertEqual(set(p["beats"][1]), {"title", "accent", "bullets", "start", "end", "bulletsAt"})
        self.assertEqual(set(p["words"][0]), {"w", "start", "end"})
        json.dumps(p)


class Fallback(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "beats.json").write_text(json.dumps({"title": "T", "series": "", "beats": BEATS}))
        (self.dir / "voice.m4a").write_bytes(b"")
        words = spoken(b["say"] for b in BEATS)
        self.t = {"duration": 12.0, "words": words, "voice": "voice.m4a", **timing.align(BEATS, words, 12.0)}

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_no_node_uses_slides(self):
        with mock.patch.object(motion, "build_timings", return_value=self.t), \
             mock.patch.object(motion.shutil, "which", return_value=None), \
             mock.patch.object(motion, "render_slides", return_value=self.dir / "video.mp4") as slides:
            path, kind = motion.make_video(self.dir, log=lambda *_: None)
        self.assertEqual((path.name, kind), ("video.mp4", "slides"))
        slides.assert_called_once()

    def test_render_error_uses_slides(self):
        failed = subprocess.CompletedProcess([], 1, "", "boom")
        with mock.patch.object(motion, "build_timings", return_value=self.t), \
             mock.patch.object(motion.shutil, "which", return_value="/usr/bin/npx"), \
             mock.patch.object(motion, "REMOTION", self.dir), \
             mock.patch.object(motion.subprocess, "run", return_value=failed), \
             mock.patch.object(motion, "render_slides", return_value=self.dir / "video.mp4"):
            (self.dir / "node_modules").mkdir()
            _, kind = motion.make_video(self.dir, log=lambda *_: None)
        self.assertEqual(kind, "slides")

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_ffmpeg_slides_render(self):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=duration=12",
                        "-c:a", "aac", str(self.dir / "voice.m4a")], check=True)
        out = motion.render_slides(self.dir, json.loads((self.dir / "beats.json").read_text()), self.t,
                                   self.dir / "voice.m4a")
        self.assertAlmostEqual(media_duration(out), 12.0, delta=0.3)


class FakeDB:
    def __init__(self, status="requested"):
        self.status, self.writes = status, []

    def update(self, rid, fields, only_if=""):
        if only_if and only_if != self.status:
            return False
        self.writes.append(fields)
        self.status = fields.get("video_status", self.status)
        return True

    def upload(self, path, key):
        return f"https://x.supabase.co/storage/v1/object/public/videos/{key}"


class WorkerFlow(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.p = [mock.patch.object(video_worker, "VIDEOS", self.root), mock.patch.object(video_worker, "ROOT", self.root)]
        for p in self.p:
            p.start()
        self.row = {"id": "r1", "user_id": "u1", "content_id": "2026-12-20-P1-1", "topic": "RAG", "hook": "",
                    "li_draft": "post", "video_status": "requested", "video_voice_url": None,
                    "video_beats": {"title": "T", "series": "", "beats": BEATS}}
        self.log = []

    def tearDown(self):
        for p in self.p:
            p.stop()
        shutil.rmtree(self.root)

    def run_row(self, db, **kw):
        return video_worker.process(self.row, db, kw.get("write", True), kw.get("upload", False), log=self.log.append)

    def test_requested_without_voice_waits_as_scripted(self):
        db = FakeDB()
        self.assertEqual(self.run_row(db), "scripted")
        self.assertEqual(db.writes[0]["video_status"], "scripted")
        self.assertEqual(db.writes[0]["video_beats"]["beats"][0]["say"], BEATS[0]["say"])
        self.assertTrue((self.root / "2026-12-20-P1-1" / "script.md").exists())

    def test_with_voice_ends_ready(self):
        db = FakeDB()
        folder = self.root / "2026-12-20-P1-1"
        folder.mkdir()
        (folder / "voice.m4a").write_bytes(b"x")
        with mock.patch("pipeline.motion.make_video", return_value=(folder / "video-motion.mp4", "motion")):
            self.assertEqual(self.run_row(db, upload=True), "ready")
        self.assertEqual([w["video_status"] for w in db.writes], ["scripted", "rendering", "ready"])
        self.assertEqual(db.writes[-1]["video_kind"], "motion")
        self.assertTrue(db.writes[-1]["video_url"].endswith("/videos/u1/2026-12-20-P1-1.mp4"))

    def test_render_error_marks_failed(self):
        db = FakeDB("scripted")
        self.row["video_status"] = "scripted"
        folder = self.root / "2026-12-20-P1-1"
        folder.mkdir()
        (folder / "voice.m4a").write_bytes(b"x")
        with mock.patch("pipeline.motion.make_video", side_effect=RuntimeError("no ffmpeg")):
            self.assertEqual(self.run_row(db), "failed")
        self.assertEqual(db.writes[-1], {"video_status": "failed", "video_error": "no ffmpeg"})

    def test_claim_lost_skips(self):
        db = FakeDB("rendering")          # another run took it
        self.row["video_status"] = "scripted"
        folder = self.root / "2026-12-20-P1-1"
        folder.mkdir()
        (folder / "voice.m4a").write_bytes(b"x")
        with mock.patch("pipeline.motion.make_video") as mv:
            self.run_row(db)
        mv.assert_not_called()
        self.assertEqual(db.writes, [])

    def test_dry_run_writes_nothing(self):
        db = mock.Mock()
        self.assertEqual(self.run_row(db, write=False), "scripted")
        db.update.assert_not_called()
        self.assertTrue(any("[dry run]" in line for line in self.log))


class Freshness(unittest.TestCase):
    setUp, tearDown, run_row = WorkerFlow.setUp, WorkerFlow.tearDown, WorkerFlow.run_row

    def test_edited_post_archives_old_files(self):
        db = FakeDB()
        self.run_row(db)                                  # writes beats.json and .source
        folder = self.root / "2026-12-20-P1-1"
        (folder / "voice.m4a").write_bytes(b"old voice")
        self.row = {**self.row, "li_draft": "edited post", "video_status": "requested"}
        self.assertEqual(self.run_row(FakeDB()), "scripted")   # waits for a new voice
        self.assertFalse((folder / "voice.m4a").exists())
        old = [p for p in folder.iterdir() if p.is_dir() and p.name.startswith("old-")]
        self.assertEqual(len(old), 1)
        self.assertTrue((old[0] / "voice.m4a").exists())
        self.assertTrue((folder / "beats.json").exists())

    def test_same_post_keeps_voice(self):
        self.run_row(FakeDB())
        folder = self.root / "2026-12-20-P1-1"
        (folder / "voice.m4a").write_bytes(b"x")
        self.row = {**self.row, "video_status": "scripted"}
        with mock.patch("pipeline.motion.make_video", return_value=(folder / "video-motion.mp4", "motion")):
            self.assertEqual(self.run_row(FakeDB("scripted")), "ready")

    def test_cancelled_during_render_not_marked_ready(self):
        class CancelledDB(FakeDB):
            def update(self, rid, fields, only_if=""):
                ok = super().update(rid, fields, only_if)
                if fields.get("video_status") == "rendering":
                    self.status = None            # the app cleared it while rendering
                return ok
        db = CancelledDB("scripted")
        self.row["video_status"] = "scripted"
        folder = self.root / "2026-12-20-P1-1"
        folder.mkdir()
        (folder / "voice.m4a").write_bytes(b"x")
        with mock.patch("pipeline.motion.make_video", return_value=(folder / "video-motion.mp4", "motion")):
            self.assertEqual(self.run_row(db), "cancelled")
        self.assertEqual([w["video_status"] for w in db.writes], ["rendering"])


class MainLoop(unittest.TestCase):
    def test_one_bad_row_does_not_stop_the_rest(self):
        rows = [{"id": "a", "content_id": "a"}, {"id": "b", "content_id": "b"}]
        db = mock.Mock()
        db.jobs.return_value = rows
        seen = []

        def fake(row, *a, **k):
            seen.append(row["id"])
            if row["id"] == "a":
                raise ValueError("script needs at least 3 beats")
        with mock.patch.object(video_worker, "Supabase", return_value=db), \
             mock.patch.object(video_worker, "process", side_effect=fake), \
             mock.patch("dotenv.load_dotenv"):
            with self.assertRaises(SystemExit):
                video_worker.main([])
        self.assertEqual(seen, ["a", "b"])


class Upload(unittest.TestCase):
    def test_private_upload_returns_signed_url(self):
        resp = lambda body: mock.Mock(raise_for_status=lambda: None, json=lambda: body)
        with mock.patch.dict("os.environ", {"SUPABASE_URL": "https://p.supabase.co", "SUPABASE_SERVICE_ROLE_KEY": "k"}), \
             tempfile.NamedTemporaryFile(suffix=".mp4") as f, \
             mock.patch.object(video_worker.requests, "post",
                               side_effect=[resp({"Key": "videos/u1/c1.mp4"}),
                                            resp({"signedURL": "/object/sign/videos/u1/c1.mp4?token=t"})]) as post:
            url = video_worker.Supabase().upload(Path(f.name), "u1/c1.mp4")
        self.assertEqual(url, "https://p.supabase.co/storage/v1/object/sign/videos/u1/c1.mp4?token=t")
        self.assertEqual(post.call_args_list[0].args[0], "https://p.supabase.co/storage/v1/object/videos/u1/c1.mp4")
        self.assertEqual(post.call_args_list[1].kwargs["json"], {"expiresIn": 7 * 24 * 3600})


if __name__ == "__main__":
    unittest.main()
