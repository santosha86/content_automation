"""Typefully (API v2): drafts by default, scheduled posts only after Santosh's approval.

Two paths, and only two:
- `--send` creates plain DRAFTS. No publish time is sent. Nothing goes out.
- `--schedule` sets a publish time, but only for items Santosh approved with `--approve`,
  and only if the text has not changed since he approved it. The time comes from
  config/schedule.yaml. "Publish now" is never used.

    python -m pipeline.typefully content/week-01              # check only, sends nothing
    python -m pipeline.typefully content/week-01 --show       # read every post with its time
    python -m pipeline.typefully content/week-01 --send       # create the drafts
    python -m pipeline.typefully content/week-01 --approve all        # or: --approve id1,id2
    python -m pipeline.typefully content/week-01 --schedule   # approved items get their time
    python -m pipeline.typefully --list scheduled          # what is waiting / what went out

API reference: https://typefully.com/docs/api (v1 stopped working on 15 June 2026).
"""
import argparse
import hashlib
import json
import os
import sys
import time
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
import yaml

from .util import ROOT  # also loads .env

API = "https://api.typefully.com/v2"
SENT_FILE = ROOT / "state" / "typefully_sent.json"
LIMITS = {"x": 280, "linkedin": 3000}       # characters per post
MAX_X_IMAGES = 4                            # safe limit; higher limits are not confirmed
HYPE = ["game-changer", "insane", "mind-blowing", "revolutionary",
        "in today's fast-paced world", "let's dive in"]  # brand kit: words to avoid


# ---------- API ----------

def _call(method: str, path: str, body: dict = None) -> dict:
    key = os.getenv("TYPEFULLY_API_KEY")
    if not key:
        raise RuntimeError("set TYPEFULLY_API_KEY in .env (a v2 key; v1 keys do not work)")
    r = requests.request(method, API + path, json=body, timeout=30,
                         headers={"Authorization": f"Bearer {key}"})
    if not r.ok:
        raise RuntimeError(f"Typefully {method} {path}: HTTP {r.status_code} {r.text[:300]}")
    return r.json()


def social_set_id() -> str:
    """TYPEFULLY_SOCIAL_SET_ID from .env, or the only social set on the account."""
    sid = os.getenv("TYPEFULLY_SOCIAL_SET_ID")
    if sid:
        return sid
    sets = _call("GET", "/social-sets")["results"]
    if len(sets) != 1:
        names = ", ".join(f'{s["id"]} ({s["username"]})' for s in sets) or "none"
        raise RuntimeError(f"set TYPEFULLY_SOCIAL_SET_ID in .env. Social sets found: {names}")
    return str(sets[0]["id"])


def upload(sid: str, path: Path, wait_s: int = 120) -> str:
    """Upload one file and return its media_id once Typefully has processed it."""
    m = _call("POST", f"/social-sets/{sid}/media/upload", {"file_name": path.name})
    # Plain PUT of the bytes. No Content-Type or auth header: the signed URL rejects them.
    put = requests.put(m["upload_url"], data=path.read_bytes(), timeout=120)
    if put.status_code not in (200, 204):
        raise RuntimeError(f"upload of {path.name} failed: HTTP {put.status_code}")
    end = time.time() + wait_s
    while time.time() < end:
        s = _call("GET", f"/social-sets/{sid}/media/{m['media_id']}")
        if s["status"] == "ready":
            return m["media_id"]
        if s["status"] == "failed":
            raise RuntimeError(f"Typefully could not process {path.name}: {s.get('error_reason')}")
        time.sleep(2)
    raise RuntimeError(f"{path.name} still processing after {wait_s}s")


def create_draft(sid: str, platform: str, posts: list[dict], title: str = "",
                 publish_at: datetime = None) -> dict:
    """posts: [{"text": str, "media_ids": [..]}]. A plain draft unless publish_at is given.
    Only run() passes publish_at, and only for approved items."""
    body = {"platforms": {platform: {"enabled": True, "posts": posts}}}
    if title:
        body["draft_title"] = title
    if publish_at:
        body["publish_at"] = publish_at.isoformat()
    return _call("POST", f"/social-sets/{sid}/drafts", body)


def drafts(status: str = "") -> list[dict]:
    """Latest 50 drafts. status: draft | scheduled | published | error (empty = all)."""
    q = "?limit=50&order_by=-updated_at" + (f"&status={status}" if status else "")
    return _call("GET", f"/social-sets/{social_set_id()}/drafts{q}").get("results", [])


def show_typefully(status: str = "") -> None:
    for d in drafts(status):
        when = d.get("published_at") or d.get("scheduled_date") or ""
        link = d.get("linkedin_published_url") or d.get("x_published_url") or d.get("private_url") or ""
        print(f'{d.get("status", ""):10}{str(when)[:16]:18}{(d.get("preview") or "")[:60]!r}  {link}')


# ---------- checks ----------

def blocked_terms() -> list[str]:
    """Names that must never appear (employer, clients). Kept in .env, not in the repo."""
    return [t.strip() for t in os.getenv("BRAND_BLOCKED_TERMS", "").split(",") if t.strip()]


def resolve_media(folder: Path, patterns: list[str]) -> tuple[list[Path], list[str]]:
    files, missing = [], []
    for p in patterns or []:
        plain = not any(ch in p for ch in "*?[")
        found = ([folder / p] if (folder / p).exists() else []) if plain else sorted(folder.glob(p))
        files += found
        if not found:
            missing.append(p)
    return files, missing


def check(item: dict, folder: Path) -> list[str]:
    """Reasons this item must not be sent. Empty list = ok."""
    problems = []
    platform = item.get("platform")
    if platform not in LIMITS:
        return [f"platform must be x or linkedin, got {platform!r}"]
    for n, post in enumerate(item.get("posts") or [], 1):
        text = (post.get("text") or "").strip()
        low = text.lower()
        if "[confirm" in low:
            problems.append(f"post {n}: still has [CONFIRM]")
        if len(text) > LIMITS[platform]:
            problems.append(f"post {n}: {len(text)} characters, limit {LIMITS[platform]}")
        for w in HYPE + blocked_terms():
            if w.lower() in low:
                problems.append(f"post {n}: contains a blocked word or name")
        files, missing = resolve_media(folder, post.get("media"))
        problems += [f"post {n}: file not found: {m}" for m in missing]
        pdfs = [f for f in files if f.suffix.lower() == ".pdf"]
        if pdfs and (platform != "linkedin" or len(files) > 1):
            problems.append(f"post {n}: a PDF works on LinkedIn only, one PDF and nothing else")
        if platform == "x" and len(files) > MAX_X_IMAGES:
            problems.append(f"post {n}: {len(files)} images, limit {MAX_X_IMAGES} per X post")
        if not text and not files:
            problems.append(f"post {n}: empty")
    if not item.get("posts"):
        problems.append("no posts")
    if platform == "linkedin" and len(item.get("posts") or []) > 1:
        problems.append("LinkedIn takes one post, not a thread")
    return problems


# ---------- times and approval ----------

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _now() -> datetime:
    return datetime.now().astimezone()


def schedule_cfg() -> dict:
    return yaml.safe_load((ROOT / "config" / "schedule.yaml").read_text())


def slot_times(plan: dict, cfg: dict = None) -> dict:
    """item id -> the time it goes out (None when the day has no free slot).
    An item may set `at: "2026-12-16 16:00"`, or `date:`, or `day:` (counted from plan start)."""
    cfg = cfg or schedule_cfg()
    tz, used, out = ZoneInfo(cfg["timezone"]), {}, {}
    for item in plan["items"]:
        if item.get("at"):
            at = item["at"] if isinstance(item["at"], datetime) else datetime.fromisoformat(str(item["at"]))
            out[item["id"]] = at.replace(tzinfo=tz)
            continue
        d = item.get("date")
        if not d and plan.get("start") and item.get("day") in DAYS:
            d = plan["start"] + timedelta(days=(DAYS.index(item["day"]) - plan["start"].weekday()) % 7)
        if not isinstance(d, date):
            out[item["id"]] = None
            continue
        times = cfg["slots"].get(item.get("platform"), {}).get(DAYS[d.weekday()], [])
        n = used.get((item.get("platform"), d), 0)
        used[(item.get("platform"), d)] = n + 1
        out[item["id"]] = datetime.combine(d, dtime.fromisoformat(times[n]), tz) if n < len(times) else None
    return out


def _approvals(folder: Path) -> dict:
    f = folder / "approved.json"
    return json.loads(f.read_text()) if f.exists() else {}


def approve(folder: Path, ids: set[str]) -> list[str]:
    """Record Santosh's approval of the current text. `ids` = {"all"} approves every item
    that passes the checks. Changing a post afterwards cancels its approval."""
    plan = yaml.safe_load((folder / "posts.yaml").read_text())
    approved, done = _approvals(folder), []
    for item in plan["items"]:
        if ("all" in ids or item["id"] in ids) and not check(item, folder):
            approved[item["id"]] = _fingerprint(item)
            done.append(item["id"])
    (folder / "approved.json").write_text(json.dumps(approved, indent=1, sort_keys=True))
    return done


def show(folder: Path) -> None:
    """Everything in one place for the weekly review."""
    plan = yaml.safe_load((folder / "posts.yaml").read_text())
    times, approved = slot_times(plan), _approvals(folder)
    for item in plan["items"]:
        when = times[item["id"]]
        problems = check(item, folder)
        state = "BLOCKED: " + "; ".join(problems) if problems else (
            "approved" if approved.get(item["id"]) == _fingerprint(item) else "waiting for approval")
        print(f'\n=== {item["id"]} | {item["platform"]} | {when:%a %d %b %H:%M} | {state}' if when
              else f'\n=== {item["id"]} | {item["platform"]} | no time slot | {state}')
        for n, post in enumerate(item.get("posts") or [], 1):
            files, _ = resolve_media(folder, post.get("media"))
            print((f"--- post {n}\n" if len(item["posts"]) > 1 else "") + (post.get("text") or "").strip()
                  + (f"\n[{len(files)} file(s): {files[0].name}{' ...' if len(files) > 1 else ''}]" if files else ""))


# ---------- run ----------

def _fingerprint(item: dict) -> str:
    return hashlib.sha256(json.dumps(item, sort_keys=True, default=str).encode()).hexdigest()[:12]


def run(folder: Path, send: bool = False, only: set[str] = None, schedule: bool = False) -> int:
    plan = yaml.safe_load((folder / "posts.yaml").read_text())
    sent = json.loads(SENT_FILE.read_text()) if SENT_FILE.exists() else {}
    times = slot_times(plan) if schedule else {}
    approved = _approvals(folder) if schedule else {}
    sid = social_set_id() if send or schedule else None
    blocked = 0
    for item in plan["items"]:
        if only and item["id"] not in only:
            continue
        key = f'{folder.name}/{item["id"]}'
        head = f'{item.get("day", ""):4}{item["platform"]:9}{item["id"]:22}'
        problems = check(item, folder)
        fp = _fingerprint(item)
        prev = sent.get(key, {})                       # an earlier draft of this item, any text
        when = None
        if schedule and not problems:
            when = times.get(item["id"])
            if approved.get(item["id"]) != fp:
                if prev.get("scheduled_at") and prev.get("fingerprint") != fp:
                    blocked += 1
                    print(f"{head}CHANGED after scheduling: the OLD text is still scheduled in Typefully. "
                          f'Approve again and run --schedule to replace it.  {prev.get("url", "")}')
                else:
                    print(f"{head}not approved, left alone")
                continue
            if when is None:
                problems = ["no time slot for this day in config/schedule.yaml"]
            elif when <= _now() + timedelta(minutes=5):
                problems = [f"its time has passed ({when:%a %d %b %H:%M})"]
        if problems:
            blocked += 1
            print(f"{head}BLOCKED  " + "; ".join(problems))
            continue
        old = prev if prev.get("fingerprint") == fp else {}
        if schedule and old.get("scheduled_at") == when.isoformat():
            print(f"{head}already scheduled for {when:%a %d %b %H:%M}")
            continue
        if not schedule and old:
            print(f'{head}already in Typefully  {old["url"]}')
            continue
        if not send and not schedule:
            print(f"{head}ok" + ("  (text changed since last send)" if key in sent else ""))
            continue
        if old:        # same text is already in Typefully: only give it its time
            d = _call("PATCH", f'/social-sets/{sid}/drafts/{old["draft_id"]}', {"publish_at": when.isoformat()})
            d = {**d, "id": old["draft_id"], "private_url": old["url"]}
        else:
            posts = []
            for post in item["posts"]:
                files, _ = resolve_media(folder, post.get("media"))
                p = {"text": (post.get("text") or "").strip()}
                if files:
                    p["media_ids"] = [upload(sid, f) for f in files]
                posts.append(p)
            title = f'W{plan.get("week", "")} {item.get("day", "")} {item["id"]}'
            if item.get("doc_title"):
                title += f' | document title: {item["doc_title"]}'
            d = None
            if prev.get("draft_id"):
                # The text changed: replace the earlier draft, never make a second one. Without
                # approval (--send) its publish time is removed, so changed text cannot go out.
                body = {"platforms": {item["platform"]: {"enabled": True, "posts": posts}}, "draft_title": title,
                        "publish_at": when.isoformat() if when else None}
                try:
                    d = _call("PATCH", f'/social-sets/{sid}/drafts/{prev["draft_id"]}', body)
                    d = {**d, "id": prev["draft_id"], "private_url": prev.get("url", "")}
                except RuntimeError as e:
                    if "HTTP 404" not in str(e):       # 404: he deleted it in Typefully, make a new one
                        raise
            if d is None:
                d = create_draft(sid, item["platform"], posts, title, publish_at=when)
        sent[key] = {"draft_id": d["id"], "url": d.get("private_url", ""), "fingerprint": fp}
        if when:
            sent[key]["scheduled_at"] = when.isoformat()
        SENT_FILE.parent.mkdir(exist_ok=True)
        SENT_FILE.write_text(json.dumps(sent, indent=1))
        print(f'{head}scheduled for {when:%a %d %b %H:%M}  {sent[key]["url"]}' if when
              else f'{head}draft created  {sent[key]["url"]}')
    if schedule:
        print("\nOnly approved posts were scheduled. Change or cancel any of them in Typefully.")
    elif send:
        print("\nDrafts only. Nothing is scheduled or posted. Approve, then run with --schedule.")
    else:
        print("\nCheck only. Nothing was sent. Add --send to create the drafts in Typefully.")
    return 1 if blocked else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Send a week of posts to Typefully as drafts.")
    ap.add_argument("folder", type=Path, nargs="?", help="folder with posts.yaml, e.g. content/week-01")
    ap.add_argument("--list", nargs="?", const="", metavar="STATUS",
                    help="list what is in Typefully: draft, scheduled, published (empty = all)")
    ap.add_argument("--send", action="store_true", help="create the drafts (default: check only)")
    ap.add_argument("--show", action="store_true", help="print every post with its time and state")
    ap.add_argument("--approve", default="", metavar="IDS", help="'all' or comma-separated item ids")
    ap.add_argument("--schedule", action="store_true", help="give approved items their publish time")
    ap.add_argument("--only", default="", help="comma-separated item ids")
    a = ap.parse_args()
    if a.list is not None:
        show_typefully(a.list)
        sys.exit(0)
    if not a.folder:
        ap.error("give a folder, or --list")
    if a.show:
        show(a.folder)
        sys.exit(0)
    if a.approve:
        done = approve(a.folder, set(a.approve.split(",")))
        print(f"Approved {len(done)}: {', '.join(done) or 'none'}")
        sys.exit(0)
    try:
        sys.exit(run(a.folder, a.send, set(filter(None, a.only.split(","))), schedule=a.schedule))
    except RuntimeError as e:
        sys.exit(f"Stopped: {e}")
