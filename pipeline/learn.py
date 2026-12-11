"""Weekly learning: what did the posts do, and what should change next week.

    python -m pipeline.learn --probe      # one look at Typefully's raw analytics answer
    python -m pipeline.learn              # report -> output/learn/<date>.md

Read-only. It changes no setting by itself: the report gives findings, you decide.
Field names of the analytics answer are mapped in config/analytics.yaml (see the note there).
"""
import argparse
import json
from collections import defaultdict
from datetime import date, datetime
from statistics import median
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import yaml

from . import typefully as tf
from .util import ROOT

OUT = ROOT / "output" / "learn"
METRICS = ["impressions", "engagements", "likes", "replies", "reposts", "bookmarks"]
MIN_POSTS = 3      # fewer posts than this in a group: no conclusion


def cfg() -> dict:
    return yaml.safe_load((ROOT / "config" / "analytics.yaml").read_text())


def fetch(platform: str, c: dict = None) -> list[dict]:
    c = c or cfg()
    q = ("?" + urlencode(c["query"])) if c.get("query") else ""
    r = tf._call("GET", f"/social-sets/{tf.social_set_id()}/analytics/{platform}/posts{q}")
    return r.get("results", []) if isinstance(r, dict) else r


def normalise(raw: dict, platform: str, fields: dict) -> dict:
    flat = dict(raw)
    for nest in ("metrics", "stats", "analytics"):
        if isinstance(raw.get(nest), dict):
            flat.update(raw[nest])
    row = {"platform": platform}
    for ours, names in fields.items():
        row[ours] = next((flat[n] for n in names if flat.get(n) is not None), None)
    for m in METRICS:
        row[m] = row[m] if isinstance(row.get(m), (int, float)) else None
    return row


def _when(row: dict, tz: ZoneInfo):
    try:
        return datetime.fromisoformat(str(row["published_at"]).replace("Z", "+00:00")).astimezone(tz)
    except (TypeError, ValueError):
        return None


def report(rows: list[dict], tz_name: str = None) -> str:
    tz = ZoneInfo(tz_name or tf.schedule_cfg()["timezone"])
    lines = [f"# Weekly learning, {date.today().isoformat()}", ""]
    for platform in sorted({r["platform"] for r in rows}):
        posts = [r for r in rows if r["platform"] == platform and r["impressions"] is not None]
        lines += [f"## {platform}", ""]
        if not posts:
            lines += ["No posts with numbers yet.", ""]
            continue
        imp = [p["impressions"] for p in posts]
        eng = sum(p["engagements"] or 0 for p in posts)
        lines += [f"- Posts with numbers: {len(posts)}",
                  f"- Impressions: {sum(imp)} in total, {round(median(imp))} for a typical post (median)",
                  f"- Engagement rate: {eng / sum(imp):.1%}" if sum(imp) and eng else "- Engagement rate: not available", ""]
        ranked = sorted(posts, key=lambda p: p["impressions"], reverse=True)
        show = lambda p: f"  - {p['impressions']} impressions: {(p['text'] or '')[:70]!r} {p['url'] or ''}".rstrip()
        lines += ["Best:"] + [show(p) for p in ranked[:3]]
        if len(ranked) > 3:
            lines += ["Weakest:"] + [show(p) for p in ranked[-3:]]
        slots = defaultdict(list)
        for p in posts:
            t = _when(p, tz)
            if t:
                slots[f"{t:%a} {t:%H}:00"].append(p["impressions"])
        full = {k: v for k, v in slots.items() if len(v) >= MIN_POSTS}
        lines += ["", "Finding:"]
        if len(full) >= 2:
            best, worst = max(full, key=lambda k: median(full[k])), min(full, key=lambda k: median(full[k]))
            lines.append(f"  - Best time so far: {best} (typical {round(median(full[best]))} impressions, {len(full[best])} posts). "
                         f"Weakest: {worst} ({round(median(full[worst]))}, {len(full[worst])} posts). "
                         "Consider moving the weak slot in config/schedule.yaml.")
        else:
            lines.append(f"  - Not enough posts per time slot yet to compare (need {MIN_POSTS} or more in at least 2 slots). Keep the schedule.")
        lines.append("")
    if len(lines) == 2:
        lines += ["No posts found.", ""]
    return "\n".join(lines)


def run() -> str:
    c = cfg()
    rows = [normalise(r, p, c["fields"]) for p in c["platforms"] for r in fetch(p, c)]
    OUT.mkdir(parents=True, exist_ok=True)
    text = report(rows)
    (OUT / f"{date.today().isoformat()}.md").write_text(text)
    return text


def probe() -> None:
    c = cfg()
    for p in c["platforms"]:
        try:
            raw = fetch(p, c)
        except RuntimeError as e:
            print(f"{p}: {e}\n  If it names a missing parameter, add it under `query` in config/analytics.yaml.")
            continue
        (ROOT / "state").mkdir(exist_ok=True)
        (ROOT / "state" / f"analytics_{p}.json").write_text(json.dumps(raw, indent=1)[:200000])
        first = raw[0] if raw else {}
        print(f"{p}: {len(raw)} posts. Field names: {sorted(first)}")
        row = normalise(first, p, c["fields"]) if first else {}
        missing = [k for k in ("impressions", "published_at", "text") if row.get(k) is None]
        print("  Mapping looks right." if first and not missing else
              f"  Not mapped yet: {missing or 'no posts to check'}. Fix the lists in config/analytics.yaml.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Weekly learning from Typefully analytics.")
    ap.add_argument("--probe", action="store_true")
    try:
        probe() if ap.parse_args().probe else print(run())
    except RuntimeError as e:
        raise SystemExit(f"Stopped: {e}")
