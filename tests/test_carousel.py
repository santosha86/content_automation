"""One topic -> LinkedIn post + X thread + carousel + one draft payload. LLM is stubbed.

    python -m unittest tests.test_carousel      (needs Chrome; skipped without it)
"""
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import carousel, social
from pipeline.screencap import _chrome_bin

OUTLINE = {"series": "Architecture in 60", "eyebrow": "For anyone building with LLMs", "slides": [
    {"title": "RAG or fine-tuning?", "accent": "Wrong question.", "sub": "Ask what changes.", "bullets": []},
    {"title": "Why it matters", "accent": "", "sub": "Teams pick a tool before the problem.", "bullets": ["Cost", "Delay", "Rework"]},
    *[{"title": f"Point {i}", "accent": "", "sub": "", "bullets": ["First short bullet", "Second short bullet"]} for i in range(1, 5)],
    {"title": "Recap", "accent": "", "sub": "", "bullets": ["One", "Two", "Three", "Four"]},
    {"title": "Facts change: RAG.", "accent": "Behaviour: fine-tune.", "sub": "", "bullets": []}]}
POSTS = {"linkedin": "Stop asking RAG or fine-tuning.\n\nAsk what changes.\n\nWhat would you add?",
         "twitter": ["RAG or fine-tuning is the wrong question.", "Facts change: RAG.", "Agree or not?"]}


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


@unittest.skipUnless(_chrome_bin(), "Chrome not found")
class Carousel(unittest.TestCase):
    def test_render_makes_8_slides_and_an_8_page_pdf(self):
        with tempfile.TemporaryDirectory() as d:
            files = carousel.render(OUTLINE, Path(d))
            self.assertEqual([p.name for p in files["images"]], [f"slide-{i:02d}.png" for i in range(1, 9)])
            for p in files["images"]:
                self.assertEqual(png_size(p), (1080, 1350))
                self.assertGreater(p.stat().st_size, 10_000)
            pdf = files["pdf"].read_bytes()
            self.assertTrue(pdf.startswith(b"%PDF"))
            self.assertEqual(pdf.count(b"/Type /Page") - pdf.count(b"/Type /Pages"), 8)

    def test_package_writes_files_and_a_draft_payload_without_network(self):
        def fake_llm(prompt, **kw):
            return OUTLINE if kw.get("stage") == "carousel.outline" else POSTS

        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"TYPEFULLY_API_KEY": ""}), \
                mock.patch.object(social, "ROOT", Path(d)), \
                mock.patch.object(social, "llm_json", fake_llm), mock.patch.object(carousel, "llm_json", fake_llm), \
                mock.patch("requests.request", side_effect=AssertionError("network call")), \
                mock.patch("requests.put", side_effect=AssertionError("network call")):
            r = social.package(topic="RAG or fine-tuning?", to_typefully=True, log=lambda *_: None)
            out = Path(d) / "output" / "social" / "rag-or-fine-tuning"
            self.assertEqual(sorted(p.name for p in out.iterdir()),
                             ["carousel-images", "carousel.json", "carousel.pdf", "linkedin.md", "package.json", "x-thread.md"])
            self.assertEqual(json.loads((out / "package.json").read_text())["typefully"]["status"], "dry_run")
        body = r["typefully"]["would_create"]
        self.assertEqual(body["platforms"]["linkedin"]["posts"][0]["media_ids"], ["carousel.pdf"])
        self.assertEqual([len(p.get("media_ids", [])) for p in body["platforms"]["x"]["posts"]], [4, 4, 0])
        self.assertNotIn("publish_at", body)


if __name__ == "__main__":
    unittest.main()
