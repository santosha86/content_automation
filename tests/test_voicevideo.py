"""Script -> voice -> video. Run: python -m unittest tests.test_voicevideo
Model is stubbed, the "voice" is a generated tone. Needs Chrome and ffmpeg (skipped without)."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import voicevideo as vv
from pipeline.screencap import _chrome_bin

SCRIPT = {"title": "RAG or fine-tuning? Wrong question.", "series": "Architecture in 60", "beats": [
    {"say": "Stop asking RAG or fine-tuning. It is the wrong question.", "title": "RAG or fine-tuning?", "accent": "Wrong question.", "bullets": []},
    {"say": "Ask what changes. Your facts, or the behaviour you want from the model. " * 2, "title": "What changes?", "accent": "", "bullets": ["Facts", "Behaviour"]},
    {"say": "If facts change, use retrieval.", "title": "Facts change", "accent": "Use RAG", "bullets": ["Policies", "Prices", "Manuals"]},
    {"say": "Decide with an eval set. Follow for the next one.", "title": "Measure first.", "accent": "Then choose.", "bullets": []}]}


def probe(path, entries):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", entries, "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


class Script(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        p = mock.patch.object(vv, "VIDEOS", self.tmp)
        p.start()
        self.addCleanup(p.stop)

    def test_script_files(self):
        with mock.patch.object(vv, "llm_json", return_value=SCRIPT) as llm:
            folder = vv.write_script("RAG or fine-tuning?", notes="source: my own review notes")
        self.assertEqual(folder.name, "rag-or-fine-tuning")
        md = (folder / "script.md").read_text()
        self.assertIn("**1.** Stop asking RAG or fine-tuning.", md)
        self.assertIn("voice.m4a", md)
        self.assertEqual(len(json.loads((folder / "beats.json").read_text())["beats"]), 4)
        self.assertIn("no employer", llm.call_args[0][0])
        self.assertIn("my own review notes", llm.call_args[0][0])

    def test_a_bad_script_is_refused(self):
        for bad in ({}, {"beats": []}, {"beats": [{"say": "one"}, {"say": ""}, "x"]}):
            with mock.patch.object(vv, "llm_json", return_value=bad), self.assertRaises(ValueError):
                vv.write_script("t")

    def test_durations_follow_the_words_and_fill_the_recording(self):
        d = vv.durations(SCRIPT["beats"], 60.0)
        self.assertAlmostEqual(sum(d), 60.0, places=1)
        self.assertEqual(d.index(max(d)), 1)                    # the longest beat gets the longest slide
        self.assertTrue(all(x >= 1.4 for x in vv.durations(SCRIPT["beats"], 8.0)))

    def test_build_without_a_recording_says_what_to_do(self):
        (self.tmp / "v").mkdir()
        (self.tmp / "v" / "beats.json").write_text(json.dumps(SCRIPT))
        with self.assertRaisesRegex(RuntimeError, "voice.m4a"):
            vv.build(self.tmp / "v")

    @unittest.skipUnless(_chrome_bin() and shutil.which("ffmpeg"), "needs Chrome and ffmpeg")
    def test_build_makes_a_vertical_video_as_long_as_the_voice(self):
        folder = self.tmp / "v"
        folder.mkdir()
        (folder / "beats.json").write_text(json.dumps(SCRIPT))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=9",
                        "-c:a", "aac", str(folder / "voice.m4a")], check=True)
        out = vv.build(folder)
        streams = probe(out, "stream=codec_type,width,height,r_frame_rate:format=duration")
        video = next(s for s in streams["streams"] if s["codec_type"] == "video")
        self.assertEqual((video["width"], video["height"], video["r_frame_rate"]), (1080, 1920, "30/1"))
        self.assertTrue(any(s["codec_type"] == "audio" for s in streams["streams"]))
        self.assertAlmostEqual(float(streams["format"]["duration"]), 9.0, delta=0.3)
        self.assertEqual(len(list((folder / "slides").glob("slide-*.png"))), 4)


if __name__ == "__main__":
    unittest.main()
