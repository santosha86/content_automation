# Engagement Replies (Chrome extension)

Reply to posts from the accounts in `accounts.json`, from your own logged-in Chrome.

1. Open LinkedIn or X in a tab. Click the extension icon to open the side panel.
2. Press **Scan this tab**. The panel lists the posts on screen from accounts on your list, each with a drafted reply.
3. Read the original post and the draft side by side. Edit, then press **Approve**.
4. The extension opens the post's reply box and types your reply. You check it and press **Post** yourself.

**Redraft** asks for a new draft. **Skip** removes the card. Tick the box to include posts from accounts that are not on your list.
If Scan finds nothing (the site changed its layout), select the post text, right-click, **Draft a reply**, then paste the reply yourself.

## Setup (5 minutes)
1. Get an Anthropic API key at https://platform.claude.com (Console account, separate from your claude.ai plan; API use is billed separately).
2. Chrome > `chrome://extensions` > turn on **Developer mode** > **Load unpacked** > pick this `engagement` folder.
3. Open the side panel > **Settings** > paste the key > **Save key**.

## What it can and cannot touch
- Site access: only `x.com` and `www.linkedin.com`, plus `api.anthropic.com` for drafts.
- It reads the page only when you press **Scan** or **Approve**. Nothing runs in the background on those sites.
- It reads post text, author and post link. It has no `cookies` permission and its code never reads cookies, storage, passwords or form fields. Login cookies on both sites are HttpOnly, so page scripts cannot read them anyway.
- Your API key stays in Chrome local storage on your machine and is sent only to `api.anthropic.com`. Post text goes to Anthropic for drafting. Nothing else leaves your browser.
- LinkedIn and X see a reply typed into their reply box. They cannot see the extension's storage or your key.

## Posting
The extension never presses Post. **Approve** types your reply into the reply box and stops. You press Post yourself. There is no setting to change this.

## Files
- `accounts.json` / `accounts.md`: the account list (copied from the brand seed, Dec 2026). Four LinkedIn entries have no LinkedIn link yet (Joe Reis, Kudzai Manditereza, Walker Reynolds, Middle East AI News): they are matched by display name. The two Instagram entries are reference only; the extension does not run on Instagram. Handles marked `unconfirmed` came from memory: open each once before relying on it.
- `page.js`: the two functions that run in the tab (scan, place reply). Selectors for both sites are here.
- `sidepanel.js`: the panel, the Claude call and the voice rules (`SYSTEM`). Model: Claude Opus 5.5 at low effort.

## Tests
`python -m unittest tests.test_engagement` runs the scan, reply and panel code in Chrome against stand-in pages (needs `playwright`). It proves the logic and that Post is never pressed. It cannot prove that LinkedIn and X still use the same page layout: check that once by hand.
