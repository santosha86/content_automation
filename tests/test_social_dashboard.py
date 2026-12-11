"""Dashboard Social tab -> Typefully draft. No network, no API key.

    python -m unittest tests.test_social_dashboard

The browser test needs `playwright` and Chrome; it is skipped when they are missing.
"""
import json
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from pipeline import social, typefully

STATIC = Path(__file__).resolve().parent.parent / "pipeline" / "ui" / "static"
LINKEDIN = 'Line one with "quotes" & <tags>.\n\nIt\'s line two → done.\n\n#AI'
THREAD = ['1/🧵 Hook with "quotes"', "Second tweet.\n\nIt has a blank line inside.", "Last one. What's yours?"]


class ScheduleFunction(unittest.TestCase):
    def test_no_key_is_a_dry_run(self):
        with mock.patch.dict(os.environ, {"TYPEFULLY_API_KEY": ""}):
            r = social.schedule_typefully(["hi"], "x")
        self.assertEqual(r["status"], "dry_run")
        self.assertNotIn("publish_at", r["would_create"])

    def _send(self, **kw):
        sent = []

        def fake_call(method, path, body=None):
            sent.append((method, path, body))
            return {"id": 1, "private_url": "https://typefully.com/?d=1"}

        with mock.patch.dict(os.environ, {"TYPEFULLY_API_KEY": "k", "BRAND_BLOCKED_TERMS": "Acme Mining"}), \
                mock.patch.object(typefully, "social_set_id", lambda: "7"), \
                mock.patch.object(typefully, "upload", lambda sid, p: f"m-{p.name}"), \
                mock.patch.object(typefully, "_call", fake_call):
            return social.typefully_draft(**kw), sent

    def test_thread_from_dashboard(self):
        with mock.patch.dict(os.environ, {"TYPEFULLY_API_KEY": "k"}), \
                mock.patch.object(typefully, "social_set_id", lambda: "7"), \
                mock.patch.object(typefully, "_call", return_value={"id": 1, "private_url": "u"}) as call:
            r = social.schedule_typefully(THREAD, "x")
        self.assertEqual(r["status"], "drafted")
        body = call.call_args[0][2]
        self.assertEqual(body["platforms"], {"x": {"enabled": True, "posts": [{"text": t} for t in THREAD]}})
        self.assertNotIn("publish_at", body)

    def test_one_draft_with_post_thread_and_carousel(self):
        imgs = [Path(f"slide-{i:02d}.png") for i in range(1, 9)]
        r, sent = self._send(linkedin=LINKEDIN, tweets=THREAD, pdf=Path("carousel.pdf"), images=imgs, title="T")
        self.assertEqual(r["status"], "drafted")
        (method, path, body), = sent
        self.assertEqual((method, path), ("POST", "/social-sets/7/drafts"))
        self.assertEqual(body["platforms"]["linkedin"]["posts"][0]["media_ids"], ["m-carousel.pdf"])
        self.assertEqual([len(p.get("media_ids", [])) for p in body["platforms"]["x"]["posts"]], [4, 4, 0])
        self.assertNotIn("publish_at", body)

    def test_generated_text_with_a_blocked_name_or_long_tweet_is_not_sent(self):
        for kw in ({"linkedin": "Our work at Acme Mining shows..."}, {"tweets": ["a" * 281]},
                   {"linkedin": "This is a game-changer."}):
            r, sent = self._send(**kw)
            self.assertEqual(r["status"], "blocked", kw)
            self.assertEqual(sent, [])

    def test_api_error_is_reported_not_raised(self):
        with mock.patch.dict(os.environ, {"TYPEFULLY_API_KEY": "k", "TYPEFULLY_SOCIAL_SET_ID": "7"}), \
                mock.patch.object(typefully.requests, "request", side_effect=OSError("offline")):
            self.assertEqual(social.schedule_typefully(["hi"], "linkedin")["status"], "error")


class Generate(unittest.TestCase):
    def test_short_post_only_when_asked(self):
        reply = {"linkedin": "L", "twitter": ["t1"], "x_single": "  Short point.  "}
        with mock.patch.object(social, "llm_json", return_value=reply) as llm:
            self.assertEqual(social.generate("T")["x_single"], "")
            self.assertNotIn("x_single", llm.call_args[0][0])
            r = social.generate("T", platforms=["twitter", "x_single"])
            self.assertIn('"x_single"', llm.call_args[0][0])
        self.assertEqual((r["x_single"], r["linkedin"], r["twitter"]), ("Short point.", "", ["t1"]))
        with mock.patch.object(social, "llm_json", return_value={"twitter": ["t1"]}):
            self.assertEqual(social.generate("T", platforms=["x_single"])["x_single"], "")


class ServerRoute(unittest.TestCase):
    """Calls the route function directly. fastapi is replaced by a stand-in when it is not installed."""

    @classmethod
    def setUpClass(cls):
        try:
            import fastapi  # noqa: F401
        except ModuleNotFoundError:
            class HTTPException(Exception):
                def __init__(self, status_code, detail=""):
                    self.status_code, self.detail = status_code, detail

            class FastAPI:
                def __init__(self, **kw): pass
                def mount(self, *a, **kw): pass
                def __getattr__(self, name):          # .get/.post/.delete -> decorator that keeps the function
                    return lambda *a, **kw: (lambda f: f)

            fa = types.ModuleType("fastapi"); fa.FastAPI, fa.HTTPException = FastAPI, HTTPException
            resp = types.ModuleType("fastapi.responses"); resp.FileResponse = resp.HTMLResponse = object
            sf = types.ModuleType("fastapi.staticfiles"); sf.StaticFiles = lambda **kw: None
            sys.modules.update({"fastapi": fa, "fastapi.responses": resp, "fastapi.staticfiles": sf})
        from pipeline.ui import server
        cls.server = server

    def test_rejects_bad_input(self):
        for body in ({}, {"posts": ["hi"]}, {"posts": ["hi"], "platform": "twitter"}, {"posts": ["  "], "platform": "x"}):
            with self.assertRaises(Exception) as e:
                self.server.social_schedule(body)
            self.assertEqual(e.exception.status_code, 400)

    def test_passes_posts_and_platform(self):
        with mock.patch.object(social, "schedule_typefully", return_value={"status": "drafted"}) as m:
            self.assertEqual(self.server.social_schedule({"posts": THREAD, "platform": "x"}), {"status": "drafted"})
        m.assert_called_once_with(THREAD, "x")


class BrowserButton(unittest.TestCase):
    """Loads the real index.html + app.js in Chrome with a fake backend and clicks 'send draft'."""

    def test_send_draft_buttons(self):
        try:
            from playwright.sync_api import sync_playwright
        except ModuleNotFoundError:
            self.skipTest("playwright not installed")
        sent, errors = [], []
        types_ = {".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2"}

        def handle(route):
            url = route.request.url.split("http://dash.test", 1)[1]
            if url == "/":
                return route.fulfill(body=(STATIC / "index.html").read_text(), content_type="text/html")
            if url.startswith("/static/"):
                f = STATIC / url[len("/static/"):]
                return route.fulfill(body=f.read_bytes(), content_type=types_.get(f.suffix, "text/plain"))
            if url == "/api/social/generate":
                return route.fulfill(json={"title": "t", "linkedin": LINKEDIN, "twitter": THREAD})
            if url == "/api/social/schedule":
                sent.append(json.loads(route.request.post_data))
                return route.fulfill(json={"status": "drafted", "url": "https://typefully.com/?d=1"})
            return route.fulfill(json={})

        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(channel="chrome")
            except Exception as e:
                self.skipTest(f"Chrome not available: {str(e)[:80]}")
            page = browser.new_page()
            page.route("http://dash.test/**", handle)
            page.goto("http://dash.test/")
            page.on("pageerror", lambda e: errors.append(e.stack or str(e)))
            page.click('.tab[data-view="social"]')
            page.fill("#social-topic", "any topic")
            page.click("#social-generate")
            buttons = page.locator("#social-output button", has_text="send draft")
            buttons.first.wait_for()
            self.assertEqual(buttons.count(), 2)
            self.assertEqual(page.locator("#social-output button", has_text="schedule").count(), 0)
            for i in range(2):
                buttons.nth(i).click()
                page.wait_for_function("n => document.body.innerText.includes('draft sent')", arg=i)
                page.wait_for_timeout(2700)              # button label resets after 2.5 s
            browser.close()
        # Other tabs poll endpoints that this fake backend answers with {}; only errors from
        # the Social tab code count here.
        self.assertEqual([e for e in errors if "Social" in e], [])
        self.assertEqual(sent, [{"posts": [LINKEDIN], "platform": "linkedin"}, {"posts": THREAD, "platform": "x"}])
        self.assertTrue(all("publish_at" not in s for s in sent))


if __name__ == "__main__":
    unittest.main()
