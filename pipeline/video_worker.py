"""Video worker: turns approved contentos posts into voice videos and writes the result back.

    python -m pipeline.video_worker                 # dry run: local work only, prints DB writes
    python -m pipeline.video_worker --write         # also writes status and video_url to contentos
    python -m pipeline.video_worker --write --upload  # and puts the mp4 in private Supabase Storage (signed URL)

Contract (contentos migration 013_video_contract, table content_calendar):
  picks rows with approved_at NOT NULL and video_status in (requested, scripted)
  requested -> scripted   beats written (from video_beats, or by the model from topic, hook, li_draft)
                          and waiting for the voice: content/videos/<content_id>/voice.m4a or video_voice_url
  scripted  -> rendering  claimed with a conditional PATCH, so two runs never take the same row
  rendering -> ready      video_url, video_kind (motion | slides), video_rendered_at
            -> failed     video_error
Nothing is posted anywhere: the contentos app decides what to send to Typefully.
"""
import argparse
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import requests

from .timing import find_voice
from .util import ROOT

VIDEOS = ROOT / "content" / "videos"
BUCKET = "videos"                 # private (contentos migration 014)
SIGNED_SECONDS = 7 * 24 * 3600
FIELDS = "id,user_id,content_id,topic,hook,li_draft,video_status,video_beats,video_voice_url"

_PROMPT = """Write a script for a 60 to 120 second vertical video that this person will read aloud.
{brand}

It turns this approved LinkedIn post into a voice video. Keep its facts; add none.
TOPIC: {topic}
HOOK: {hook}
POST:
{post}

Rules:
- 6 to 9 beats. Beat 1 is the hook (no greeting, no name). The last beat is the one takeaway
  plus "Follow for the next one."
- `say` is what he reads: spoken language, short sentences, 15 to 40 words per beat.
- The slide shows a few words only: it supports the voice, it does not repeat it.
Reply JSON only:
{{"title": "<video title, max 60 characters>", "series": "<Architecture in 60 | Plant Floor to Model | Sovereign AI Stack | Build Log | Architect's Take>",
  "beats": [{{"say": "<spoken text>", "title": "<slide title, max 6 words>", "accent": "<orange words, max 4, may be empty>",
             "bullets": ["<max 3 bullets, max 6 words each, may be empty>"]}}]}}"""


class Supabase:
    def __init__(self):
        self.url = (os.getenv("SUPABASE_URL") or "").rstrip("/")
        self.key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or ""
        if not self.url or not self.key:
            raise SystemExit("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env")

    def _h(self, **extra) -> dict:
        return {"apikey": self.key, "Authorization": f"Bearer {self.key}", **extra}

    def jobs(self, row_id: str = "", limit: int = 10) -> list[dict]:
        q = {"select": FIELDS, "approved_at": "not.is.null", "video_status": "in.(requested,scripted)",
             "order": "date.asc", "limit": str(limit)}
        if row_id:
            q["id"] = f"eq.{row_id}"
        r = requests.get(f"{self.url}/rest/v1/content_calendar", headers=self._h(), params=q, timeout=30)
        r.raise_for_status()
        return r.json()

    def update(self, row_id: str, fields: dict, only_if_status: str = "") -> bool:
        """PATCH one row; with only_if_status the write happens only if the status is still that value."""
        q = {"id": f"eq.{row_id}"}
        if only_if_status:
            q["video_status"] = f"eq.{only_if_status}"
        r = requests.patch(f"{self.url}/rest/v1/content_calendar", params=q, json=fields, timeout=30,
                           headers=self._h(Prefer="return=representation"))
        r.raise_for_status()
        return bool(r.json())

    def upload(self, path: Path, key: str) -> str:
        """Upload to the private bucket and return a signed URL (the app re-signs before sending)."""
        with open(path, "rb") as f:
            r = requests.post(f"{self.url}/storage/v1/object/{BUCKET}/{key}", data=f, timeout=600,
                              headers=self._h(**{"Content-Type": "video/mp4", "x-upsert": "true"}))
        r.raise_for_status()
        r = requests.post(f"{self.url}/storage/v1/object/sign/{BUCKET}/{key}", json={"expiresIn": SIGNED_SECONDS},
                          headers=self._h(), timeout=30)
        r.raise_for_status()
        return f"{self.url}/storage/v1{r.json()['signedURL']}"

def source_hash(row: dict) -> str:
    """Fingerprint of the post text the video is made from."""
    text = "\n".join(row.get(k) or "" for k in ("topic", "hook", "li_draft"))
    return hashlib.sha256(text.encode()).hexdigest()


def archive_if_changed(folder: Path, row: dict, log=print) -> None:
    """If the post changed since this folder's script was written, move the old script,
    voice and videos to old-<time>/ so the new request starts fresh. Nothing is deleted."""
    marker = folder / ".source"
    if not (folder / "beats.json").exists():
        return
    if not marker.exists():                      # folder from before this check: assume current
        marker.write_text(source_hash(row))
        return
    if marker.read_text().strip() == source_hash(row):
        return
    old = folder / f"old-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    old.mkdir()
    for p in list(folder.iterdir()):
        if p.is_file():
            p.rename(old / p.name)
    log(f"  post changed since the last script: old files moved to {old.name}/")


def folder_for(row: dict) -> Path:
    return VIDEOS / (re.sub(r"[^A-Za-z0-9._-]+", "-", row["content_id"]).strip("-") or row["id"])


def write_script(row: dict) -> dict:
    from .social import _BRAND
    from .util import llm_json
    r = llm_json(_PROMPT.format(brand=_BRAND, topic=row.get("topic") or "", hook=row.get("hook") or "",
                                post=row.get("li_draft") or "(none)"),
                 system="You write short spoken video scripts. Output valid JSON only.",
                 station="writer", stage="video_worker.script")
    beats = [b for b in (r.get("beats") or []) if isinstance(b, dict) and (b.get("say") or "").strip()]
    if len(beats) < 3:
        raise ValueError(f"script needs at least 3 beats, got {len(beats)}")
    return {"title": r.get("title") or row.get("topic") or "", "series": r.get("series", ""), "beats": beats}


def save_script(folder: Path, data: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "beats.json").write_text(json.dumps(data, indent=2, ensure_ascii=False))
    lines = [f"# {data['title']}", "", "Read this aloud in one take, short pause between beats. "
             "Save it as voice.m4a in this folder. Edit beats.json if you change a line.", ""]
    lines += [f"**{i}.** {b['say'].strip()}\n" for i, b in enumerate(data["beats"], 1)]
    (folder / "script.md").write_text("\n".join(lines))


def fetch_voice(url: str, folder: Path) -> Path:
    ext = Path(url.split("?")[0]).suffix.lower() or ".m4a"
    out = folder / f"voice{ext}"
    r = requests.get(url, timeout=120)
    r.raise_for_status()
    out.write_bytes(r.content)
    return out


def process(row: dict, db, write: bool, upload: bool, log=print) -> str:
    """Moves one row as far as it can go. Returns the status it ends in."""
    from .motion import make_video
    folder, status, rid = folder_for(row), row["video_status"], row["id"]

    def save(fields: dict, only_if: str = "") -> bool:
        if not write:
            log(f"  [dry run] would set {sorted(fields)} = {json.dumps(fields, default=str)[:300]}")
            return True
        return db.update(rid, fields, only_if)

    log(f"{row['content_id']} ({status}) -> {folder.relative_to(ROOT)}")
    archive_if_changed(folder, row, log)
    if not (folder / "beats.json").exists():
        save_script(folder, row.get("video_beats") or write_script(row))
        (folder / ".source").write_text(source_hash(row))
        log(f"  script ready: {(folder / 'script.md').relative_to(ROOT)}")
    data = json.loads((folder / "beats.json").read_text())
    if status == "requested":
        if not save({"video_status": "scripted", "video_beats": data}, only_if="requested"):
            log("  skipped: someone else changed this row")
            return status
        status = "scripted"
    voice = find_voice(folder)
    if not voice and row.get("video_voice_url"):
        voice = fetch_voice(row["video_voice_url"], folder)
    if not voice:
        log(f"  waiting for your voice: record {(folder / 'voice.m4a').relative_to(ROOT)}")
        return status
    if not save({"video_status": "rendering", "video_error": None}, only_if="scripted"):
        log("  skipped: another run took this row")
        return status
    try:
        path, kind = make_video(folder, log=log)
        url = db.upload(path, f"{row['user_id']}/{folder.name}.mp4") if (upload and write) else str(path)
    except Exception as e:  # any failure is recorded on the row, then the next row runs
        if not save({"video_status": "failed", "video_error": str(e)[:2000]}, only_if="rendering"):
            log("  failed, but the request was cancelled meanwhile: row left as the app set it")
            return "cancelled"
        log(f"  failed: {e}")
        return "failed"
    # only_if: if the post was edited or the request cancelled during the render, the app has
    # cleared video_status; this video is then out of date and must not be attached.
    if not save({"video_status": "ready", "video_url": url, "video_kind": kind, "video_error": None,
                 "video_rendered_at": datetime.now(timezone.utc).isoformat()}, only_if="rendering"):
        log(f"  done, but the request was cancelled or the post edited meanwhile: not marked ready ({path})")
        return "cancelled"
    log(f"  ready ({kind}): {url}")
    return "ready"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Render voice videos for approved contentos posts.")
    ap.add_argument("--write", action="store_true", help="write status and video_url back (default: dry run)")
    ap.add_argument("--upload", action="store_true", help="with --write: upload the mp4 to Supabase Storage")
    ap.add_argument("--id", default="", help="only this content_calendar id")
    ap.add_argument("--limit", type=int, default=10)
    a = ap.parse_args(argv)
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    db = Supabase()
    rows = db.jobs(a.id, a.limit)
    print(f"{len(rows)} approved post(s) waiting for a video" + ("" if a.write else " (dry run: no database writes)"))
    errors = 0
    for row in rows:
        try:
            process(row, db, a.write, a.upload)
        except Exception as e:  # one bad row (script, voice download, network) must not stop the others
            errors += 1
            print(f"  error on {row.get('content_id') or row.get('id')}: {e} (row left as it was; next run retries)")
    if errors:
        raise SystemExit(f"{errors} row(s) had errors, see above")


if __name__ == "__main__":
    main()
