"""Reply extension: page functions tested in Chrome against stand-in LinkedIn and X pages.

    python -m unittest tests.test_engagement

No network. The stand-in pages are built from the selectors in engagement/page.js, so this
proves the logic (scan, place reply, never press Post). It does not prove that the live
sites still use these selectors. Skipped when playwright or Chrome is missing.
"""
import json
import re
import unittest
from pathlib import Path
from urllib.parse import urlparse

EXT = Path(__file__).resolve().parent.parent / "engagement"

X_PAGE = """<html><body>
<article data-testid="tweet"><a href="/AnthropicAI/status/111"><time>1h</time></a>
  <div data-testid="tweetText">Claude can now do X.</div><button data-testid="reply">reply</button></article>
<article data-testid="tweet"><a href="/someone/status/222"><time>2h</time></a>
  <div data-testid="tweetText">Second post</div><button data-testid="reply">reply</button></article>
<article data-testid="tweet"><div data-testid="tweetText">An ad with no link</div></article>
<script>
  window.posted = 0;
  document.querySelectorAll('[data-testid="reply"]').forEach(b => b.onclick = () => {
    document.body.insertAdjacentHTML("beforeend", `<div role="dialog">
      <div data-testid="tweetTextarea_0" contenteditable="true"></div>
      <button data-testid="tweetButton" onclick="window.posted++">Post</button></div>`);
  });
</script></body></html>"""

LI_PAGE = """<html><body>
<div data-urn="urn:li:activity:900"><div class="update-components-actor">
    <a href="https://www.linkedin.com/company/deepmind/posts"><span class="update-components-actor__title"><span aria-hidden="true">Google DeepMind</span></span></a></div>
  <div class="update-components-text">Gemini news.</div>
  <button aria-label="Comment">Comment</button><div class="box"></div></div>
<div data-urn="urn:li:activity:901"><div class="update-components-actor">
    <a href="https://www.linkedin.com/in/joe-reis/"><span class="update-components-actor__title"><span aria-hidden="true">Joe Reis</span></span></a></div>
  <div class="update-components-text">Data post.</div><button aria-label="Comment">Comment</button><div class="box"></div></div>
<script>
  window.posted = 0;
  document.querySelectorAll('button[aria-label="Comment"]').forEach(b => b.onclick = () => {
    b.nextElementSibling.innerHTML = `<div class="ql-editor" contenteditable="true"></div>
      <button class="comments-comment-box__submit-button" onclick="window.posted++">Post</button>`;
  });
</script></body></html>"""

REPLY = 'Useful. One limit: it\'s "per workspace", not per user.\nSecond line.'


class StaticFiles(unittest.TestCase):
    def test_manifest_asks_for_no_sensitive_permission(self):
        m = json.loads((EXT / "manifest.json").read_text())
        self.assertEqual(m["manifest_version"], 3)
        self.assertFalse({"cookies", "webRequest", "history", "tabs", "<all_urls>"} & set(m["permissions"]))
        self.assertEqual(sorted(m["host_permissions"]),
                         ["https://api.anthropic.com/*", "https://www.linkedin.com/*", "https://x.com/*"])

    def test_code_never_presses_post_or_reads_cookies(self):
        code = (EXT / "page.js").read_text() + (EXT / "sidepanel.js").read_text() + (EXT / "background.js").read_text()
        for banned in ("AUTO_POST", "autoPost", "tweetButton", "submit-button", "document.cookie", "localStorage"):
            self.assertNotIn(banned, code)

    def test_every_account_can_be_matched(self):
        """By link, or for LinkedIn by display name (4 entries have no LinkedIn link yet).
        The 2 Instagram entries are reference only: the extension does not run on Instagram."""
        accounts = json.loads((EXT / "accounts.json").read_text())["accounts"]
        self.assertEqual(len(accounts), 48)
        by_name, bad = [], []
        self.assertEqual(sum(a["platform"] == "Instagram" for a in accounts), 2)
        for a in (a for a in accounts if a["platform"] != "Instagram"):
            u = urlparse(a.get("url", ""))
            ok = (u.hostname == "x.com" and len(u.path) > 1) or (
                (u.hostname or "").endswith("linkedin.com") and re.match(r"^/(in|company|showcase)/[^/]+", u.path))
            if not ok:
                (by_name if a.get("platform") == "LinkedIn" and a.get("name") else bad).append(a.get("name"))
        self.assertEqual(bad, [])
        self.assertEqual(sorted(by_name), ["Joe Reis", "Kudzai Manditereza", "Middle East AI News", "Walker Reynolds"])


class PageFunctions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except ModuleNotFoundError:
            raise unittest.SkipTest("playwright not installed")
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch(channel="chrome")
        except Exception as e:
            cls.pw.stop()
            raise unittest.SkipTest(f"Chrome not available: {str(e)[:80]}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, url, html):
        page = self.browser.new_page()
        page.route("**/*", lambda r: r.fulfill(body=html, content_type="text/html"))
        page.goto(url)
        page.add_script_tag(content=(EXT / "page.js").read_text())
        self.addCleanup(page.close)
        return page

    def test_x_scan(self):
        posts = self.open("https://x.com/home", X_PAGE).evaluate("scanPage(50)")
        self.assertEqual([(p["platform"], p["author"], p["key"], p["id"]) for p in posts],
                         [("X", "@AnthropicAI", "anthropicai", "/AnthropicAI/status/111"),
                          ("X", "@someone", "someone", "/someone/status/222")])
        self.assertEqual(posts[0]["text"], "Claude can now do X.")

    def test_x_reply_is_typed_and_not_posted(self):
        page = self.open("https://x.com/home", X_PAGE)
        self.assertEqual(page.evaluate("([i, t]) => placeReply(i, t)", ["/AnthropicAI/status/111", REPLY]), "placed")
        self.assertEqual(page.inner_text('[data-testid="tweetTextarea_0"]').strip(), REPLY)
        page.wait_for_timeout(800)
        self.assertEqual(page.evaluate("window.posted"), 0)

    def test_linkedin_scan(self):
        posts = self.open("https://www.linkedin.com/feed/", LI_PAGE).evaluate("scanPage(50)")
        self.assertEqual([(p["author"], p["key"], p["id"]) for p in posts],
                         [("Google DeepMind", "company/deepmind", "urn:li:activity:900"),
                          ("Joe Reis", "in/joe-reis", "urn:li:activity:901")])
        self.assertEqual(posts[0]["url"], "https://www.linkedin.com/feed/update/urn:li:activity:900/")

    def test_linkedin_reply_goes_to_the_right_post_and_is_not_posted(self):
        page = self.open("https://www.linkedin.com/feed/", LI_PAGE)
        self.assertEqual(page.evaluate("([i, t]) => placeReply(i, t)", ["urn:li:activity:901", REPLY]), "placed")
        self.assertEqual(page.inner_text('[data-urn="urn:li:activity:901"] .ql-editor').strip(), REPLY)
        self.assertEqual(page.locator('[data-urn="urn:li:activity:900"] .ql-editor').count(), 0)
        page.wait_for_timeout(800)
        self.assertEqual(page.evaluate("window.posted"), 0)

    def test_post_gone_from_screen(self):
        page = self.open("https://x.com/home", X_PAGE)
        self.assertIn("not on screen", page.evaluate("([i, t]) => placeReply(i, t)", ["/x/status/999", "hi"]))

    def test_other_sites_are_ignored(self):
        self.assertEqual(self.open("https://example.com/", X_PAGE).evaluate("scanPage(50)"), [])


CHROME_STUB = """
window.calls = []; window.stored = {apiKey: "sk-test"};
window.scanResult = [];
window.chrome = {
  storage: {
    local: { get: async () => window.stored, set: async (o) => Object.assign(window.stored, o) },
    session: { get: async () => ({}), remove: async () => {}, onChanged: { addListener() {} } } },
  tabs: { query: async () => [{ id: 5, url: window.tabUrl }] },
  scripting: { executeScript: async ({ func, args }) => {
    window.calls.push({ fn: func.name, args });
    return [{ result: func.name === "scanPage" ? window.scanResult : "placed" }]; } },
};
"""


class Panel(PageFunctions):
    """The real side panel (sidepanel.html + .js) with a stand-in `chrome` object and a fake Claude API."""

    def panel(self, tab_url, scan_result):
        self.api = []
        page = self.browser.new_page()
        page.add_init_script(CHROME_STUB + f"window.tabUrl = {json.dumps(tab_url)}; window.scanResult = {json.dumps(scan_result)};")

        def handle(route):
            url = route.request.url
            if "api.anthropic.com" in url:
                self.api.append((route.request.headers, json.loads(route.request.post_data)))
                return route.fulfill(json={"stop_reason": "end_turn", "content": [{"type": "text", "text": " Draft reply. "}]})
            name = url.rsplit("/", 1)[1]
            kind = {"html": "text/html", "js": "text/javascript", "json": "application/json"}[name.rsplit(".", 1)[1]]
            route.fulfill(body=(EXT / name).read_text(), content_type=kind)

        page.route("**/*", handle)
        page.goto("https://ext.test/sidepanel.html")   # https: the clipboard needs a secure page, like the real extension
        page.wait_for_function("typeof listed !== 'undefined' && listed.size > 0")
        self.addCleanup(page.close)
        return page

    POSTS = [
        {"platform": "X", "id": "/AnthropicAI/status/1", "author": "@AnthropicAI", "key": "anthropicai", "text": "Launch", "url": "https://x.com/AnthropicAI/status/1"},
        {"platform": "X", "id": "/nobody/status/2", "author": "@nobody", "key": "nobody", "text": "Other", "url": "https://x.com/nobody/status/2"},
        {"platform": "LinkedIn", "id": "urn:li:activity:3", "author": "Joe Reis", "key": "in/some-slug", "text": "Data", "url": ""},
    ]

    def test_scan_shows_only_listed_accounts_and_drafts_them(self):
        page = self.panel("https://x.com/home", self.POSTS)
        page.click("#scan")
        page.wait_for_function("[...document.querySelectorAll('.card textarea')].length === 2 && [...document.querySelectorAll('.card textarea')].every(t => t.value)")
        self.assertEqual(page.locator(".card .author").all_inner_texts(), ["@AnthropicAI", "Joe Reis"])   # Joe Reis by name
        self.assertEqual(page.input_value(".card textarea >> nth=0"), "Draft reply.")
        self.assertIn("3 posts on screen, 2 to reply to", page.inner_text("#status"))
        headers, body = self.api[0]
        self.assertEqual(headers["x-api-key"], "sk-test")
        self.assertIn("Never: name an employer", body["system"])
        self.assertIn("Launch", body["messages"][0]["content"])

    def test_approve_places_the_edited_reply_and_never_asks_to_post(self):
        page = self.panel("https://x.com/home", self.POSTS[:1])
        page.click("#scan")
        page.wait_for_function("document.querySelector('.card textarea')?.value")
        page.fill(".card textarea", "My edited reply")
        page.click(".card .approve")
        page.wait_for_function("document.querySelector('.card.done')")
        call = page.evaluate("window.calls.at(-1)")
        self.assertEqual(call, {"fn": "placeReply", "args": ["/AnthropicAI/status/1", "My edited reply"]})
        self.assertIn("press Post yourself", page.inner_text(".card .st"))

    def test_scan_refuses_other_sites(self):
        page = self.panel("https://example.com/", self.POSTS)
        page.click("#scan")
        self.assertIn("Open LinkedIn or X", page.inner_text("#status"))
        self.assertEqual(page.evaluate("window.calls"), [])
        self.assertEqual(self.api, [])


# The Panel class inherits PageFunctions only for its browser setup; do not run those tests twice.
for _n in [n for n in dir(PageFunctions) if n.startswith("test_")]:
    setattr(Panel, _n, None)


if __name__ == "__main__":
    unittest.main()
