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
    def test_no_key(self):
        with mock.patch.dict(os.environ, {"TYPEFULLY_API_KEY": ""}):
            self.assertEqual(social.schedule_typefully(["hi"], "x")["status"], "not_configured")

    def test_draft_only(self):
        seen = {}

        def fake_create(sid, platform, posts, title=""):
            seen.update(sid=sid, platform=platform, posts=posts)
            return {"id": 1, "private_url": "https://typefully.com/?d=1"}

        with mock.patch.dict(os.environ, {"TYPEFULLY_API_KEY": "k"}), \
                mock.patch.object(typefully, "social_set_id", lambda: "7"), \
                mock.patch.object(typefully, "create_draft", fake_create):
            r = social.schedule_typefully(THREAD, "x")
        self.assertEqual(r, {"status": "drafted", "url": "https://typefully.com/?d=1"})
        self.assertEqual(seen, {"sid": "7", "platform": "x", "posts": [{"text": t} for t in THREAD]})

    def test_api_error_is_reported_not_raised(self):
        with mock.patch.dict(os.environ, {"TYPEFULLY_API_KEY": "k", "TYPEFULLY_SOCIAL_SET_ID": "7"}), \
                mock.patch.object(typefully.requests, "request", side_effect=OSError("offline")):
            self.assertEqual(social.schedule_typefully(["hi"], "linkedin")["status"], "error")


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
            page.on("pageerror", lambda e: errors.append(str(e)))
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
        self.assertEqual(errors, [])
        self.assertEqual(sent, [{"posts": [LINKEDIN], "platform": "linkedin"}, {"posts": THREAD, "platform": "x"}])
        self.assertTrue(all("publish_at" not in s for s in sent))


if __name__ == "__main__":
    unittest.main()
