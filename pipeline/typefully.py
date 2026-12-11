"""Typefully (API v2): send approved-for-review posts to Typefully as DRAFTS.

This module never schedules and never publishes. It does not send `publish_at`, so every
item lands in Typefully as a plain draft. You read it there and press Schedule yourself.

    python -m pipeline.typefully content/week-01           # check only, sends nothing
    python -m pipeline.typefully content/week-01 --send    # create the drafts
    python -m pipeline.typefully content/week-01 --send --only mon-li-intro,mon-x-1
    python -m pipeline.typefully --list scheduled          # what is waiting / what went out

API reference: https://typefully.com/docs/api (v1 stopped working on 15 June 2026).
"""
import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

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


def create_draft(sid: str, platform: str, posts: list[dict], title: str = "") -> dict:
    """posts: [{"text": str, "media_ids": [..]}]. Always a draft: no publish_at is sent."""
    body = {"platforms": {platform: {"enabled": True, "posts": posts}}}
    if title:
        body["draft_title"] = title
    return _call("POST", f"/social-sets/{sid}/drafts", body)


def drafts(status: str = "") -> list[dict]:
    """Latest 50 drafts. status: draft | scheduled | published | error (empty = all)."""
    q = "?limit=50&order_by=-updated_at" + (f"&status={status}" if status else "")
    return _call("GET", f"/social-sets/{social_set_id()}/drafts{q}").get("results", [])


def show(status: str = "") -> None:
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
        found = sorted(folder.glob(p))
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


# ---------- run ----------

def _fingerprint(item: dict) -> str:
    return hashlib.sha256(json.dumps(item, sort_keys=True, default=str).encode()).hexdigest()[:12]


def run(folder: Path, send: bool = False, only: set[str] = None) -> int:
    plan = yaml.safe_load((folder / "posts.yaml").read_text())
    sent = json.loads(SENT_FILE.read_text()) if SENT_FILE.exists() else {}
    sid = social_set_id() if send else None
    blocked = 0
    for item in plan["items"]:
        if only and item["id"] not in only:
            continue
        key = f'{folder.name}/{item["id"]}'
        head = f'{item.get("day", ""):4}{item["platform"]:9}{item["id"]:22}'
        problems = check(item, folder)
        if problems:
            blocked += 1
            print(f"{head}BLOCKED  " + "; ".join(problems))
            continue
        fp = _fingerprint(item)
        if sent.get(key, {}).get("fingerprint") == fp:
            print(f'{head}already in Typefully  {sent[key]["url"]}')
            continue
        if not send:
            print(f"{head}ok" + ("  (text changed since last send)" if key in sent else ""))
            continue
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
        d = create_draft(sid, item["platform"], posts, title)
        sent[key] = {"draft_id": d["id"], "url": d.get("private_url", ""), "fingerprint": fp}
        SENT_FILE.parent.mkdir(exist_ok=True)
        SENT_FILE.write_text(json.dumps(sent, indent=1))
        print(f'{head}draft created  {sent[key]["url"]}')
    if not send:
        print("\nCheck only. Nothing was sent. Add --send to create the drafts in Typefully.")
    else:
        print("\nDrafts only. Nothing is scheduled or posted. Open Typefully, read each draft, press Schedule.")
    return 1 if blocked else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Send a week of posts to Typefully as drafts.")
    ap.add_argument("folder", type=Path, nargs="?", help="folder with posts.yaml, e.g. content/week-01")
    ap.add_argument("--list", nargs="?", const="", metavar="STATUS",
                    help="list what is in Typefully: draft, scheduled, published (empty = all)")
    ap.add_argument("--send", action="store_true", help="create the drafts (default: check only)")
    ap.add_argument("--only", default="", help="comma-separated item ids")
    a = ap.parse_args()
    if a.list is not None:
        show(a.list)
        sys.exit(0)
    if not a.folder:
        ap.error("give a folder, or --list")
    sys.exit(run(a.folder, a.send, set(filter(None, a.only.split(",")))))
