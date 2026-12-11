// These two functions run inside the LinkedIn or X tab, and only when you press
// Scan or Approve in the panel. They read post text and type into a reply box.
// They never read cookies, local storage, passwords or form fields.
// The selectors match the page layout as of Dec 2026. If a site changes its
// layout, Scan finds nothing: use right-click > Draft a reply instead.

function scanPage(max) {
  const posts = [];
  if (location.hostname.endsWith("x.com")) {
    for (const el of document.querySelectorAll('article[data-testid="tweet"]')) {
      const link = [...el.querySelectorAll('a[href*="/status/"]')].find((a) => a.querySelector("time"));
      const text = el.querySelector('[data-testid="tweetText"]')?.innerText.trim();
      if (!link || !text) continue;
      const path = new URL(link.href).pathname; // /handle/status/123
      const handle = path.split("/")[1];
      posts.push({ platform: "X", id: path, author: "@" + handle, key: handle.toLowerCase(), text, url: link.href });
    }
  } else if (location.hostname.endsWith("linkedin.com")) {
    for (const el of document.querySelectorAll('[data-urn^="urn:li:activity:"]')) {
      const actor = el.querySelector(".update-components-actor a[href]") ||
        el.querySelector('a[href*="/in/"], a[href*="/company/"], a[href*="/showcase/"]');
      const text = el.querySelector(".update-components-text, .feed-shared-update-v2__description")?.innerText.trim();
      if (!actor || !text) continue;
      const m = new URL(actor.href).pathname.match(/^\/(in|company|showcase)\/([^/]+)/);
      const name = el.querySelector(".update-components-actor__title span[aria-hidden='true'], .update-components-actor__name")?.innerText.trim();
      posts.push({
        platform: "LinkedIn", id: el.dataset.urn, author: name || (m ? m[2] : "unknown"),
        key: m ? `${m[1]}/${m[2]}`.toLowerCase() : "", text,
        url: `https://www.linkedin.com/feed/update/${el.dataset.urn}/`
      });
    }
  }
  const seen = new Set();
  return posts.filter((p) => !seen.has(p.id) && seen.add(p.id)).slice(0, max);
}

async function placeReply(id, text, autoPost) {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const find = async (sel, root = document) => {
    for (let i = 0; i < 20; i++) { const e = root.querySelector(sel); if (e) return e; await wait(150); }
    return null;
  };
  let post, editor, submit;
  if (location.hostname.endsWith("x.com")) {
    post = [...document.querySelectorAll('article[data-testid="tweet"]')]
      .find((a) => a.querySelector(`a[href$="${id}"] time`));
    if (!post) return "Post is not on screen. Scroll back to it and press Approve again.";
    post.scrollIntoView({ block: "center" });
    post.querySelector('[data-testid="reply"]')?.click();
    editor = await find('[role="dialog"] [data-testid="tweetTextarea_0"]');
    submit = () => document.querySelector('[role="dialog"] [data-testid="tweetButton"]');
  } else {
    post = document.querySelector(`[data-urn="${id}"]`);
    if (!post) return "Post is not on screen. Scroll back to it and press Approve again.";
    post.scrollIntoView({ block: "center" });
    const box = '.ql-editor[contenteditable="true"], [contenteditable="true"][role="textbox"]';
    editor = post.querySelector(box);
    if (!editor) { post.querySelector('button[aria-label*="omment"]')?.click(); editor = await find(box, post); }
    submit = () => post.querySelector("button.comments-comment-box__submit-button, button[class*='submit-button']");
  }
  if (!editor) return "Could not open the reply box. The text is on your clipboard: paste it yourself.";
  editor.focus();
  document.execCommand("insertText", false, text);
  if (!autoPost) return "placed";
  await wait(400);
  const btn = submit();
  if (!btn) return "Could not find the Post button. Press it yourself.";
  btn.click();
  return "posted";
}
