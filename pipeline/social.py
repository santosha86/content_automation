"""Social posts — turn a story (or a finished video) into on-brand LinkedIn + X copy.

Same brain, different surface: the pipeline already researches and frames AI news for
video; this reuses that to draft text posts. Brand voice + format rules are encoded below
(calm, plain, architect-to-colleague) and the brand guardrails. Optionally creates a
Typefully draft (never scheduled or posted). `package()` also renders a carousel.
"""
import json
import os
from pathlib import Path

from .util import ROOT, llm_json

REVIEW_DIR = ROOT / "output" / "review"
RUNS_DIR = ROOT / "output" / "runs"

_BRAND = """Who: a Data & AI platform architect, 16 years in oil & gas, utilities, telecom and
mining. Positioning: "the architect who makes AI work in heavy industry, and keeps the data
at home." Audience: data/AI engineers and architects, IT/OT and digital leaders, builders of
self-hosted AI.
Voice: calm, direct, experienced. Plain words, short sentences, one idea per sentence. Speaks
to a smart colleague and uses "you". Light humour is fine, sarcasm is not. Never use:
game-changer, insane, mind-blowing, revolutionary, "in today's fast-paced world", "let's dive in".
Hook formulas: wrong question ("Stop asking X. Ask Y.") | failure ("Your AI pilot worked.
Production didn't.") | number ("3 things I check before any RAG project") | contrarian ("You
don't need an agent for that.") | cost/risk ("This one design choice doubles your LLM bill.").
Guardrails (never break): no employer, client, colleague or vendor names; no stock, options,
trading or financial advice; no religion or politics; no number without a source in the story;
no invented case studies.

LinkedIn post rules:
- The first 2 lines must earn the "...see more" click (use a hook formula).
- Then 5-8 short lines: the insight, 3 points as "→ " lines, then one question as the CTA
  (e.g. "What would you add?"). A blank line between blocks. Max ~1300 characters.
- 0-3 hashtags, only at the very end. Post natively: no link in the body unless essential.

X thread rules:
- Tweet 1: the hook as one standalone post. Tweets 2..N (3-5 total): one point each.
  Last tweet: the takeaway + "Agree or not?". Each tweet <= 280 characters.
  Max 2 hashtags, last tweet only."""


def context_from_slug(slug: str) -> dict:
    """Pull the richest available framing for a rendered/planned run."""
    ctx = {"title": slug, "hook": "", "summary": "", "url": ""}
    meta = REVIEW_DIR / slug / "metadata.json"
    if meta.exists():
        try:
            m = json.loads(meta.read_text())
            ctx["title"] = (m.get("youtube") or {}).get("title") or (m.get("topic") or {}).get("title") or slug
            ctx["hook"] = m.get("hook_text", "")
            ctx["summary"] = (m.get("youtube") or {}).get("description", "")
            ctx["url"] = m.get("source_article", "") or (m.get("topic") or {}).get("url", "")
        except Exception:
            pass
    sb = RUNS_DIR / slug / "storyboard.json"
    if sb.exists() and not ctx["summary"]:
        try:
            s = json.loads(sb.read_text())
            ctx["title"] = s.get("topic", {}).get("title", ctx["title"])
            ctx["hook"] = s.get("hook", {}).get("text", ctx["hook"])
            ctx["summary"] = " ".join(b.get("narration", "") for b in s.get("beats", []))
            ctx["url"] = s.get("topic", {}).get("source_url", ctx["url"])
        except Exception:
            pass
    return ctx


def generate(title: str, hook: str = "", summary: str = "", url: str = "",
             platforms: list[str] = None) -> dict:
    """Draft on-brand posts. Returns {linkedin: str, twitter: [tweets], x_single: str, title}.
    "x_single" in platforms adds one standalone X post (same model call, no extra cost)."""
    platforms = platforms or ["linkedin", "twitter"]
    want = ", ".join(platforms)
    single = ("\n  \"x_single\": \"<ONE standalone X post, max 240 characters: a different point "
              "from the thread, not a teaser for it, no link, no hashtags>\","
              if "x_single" in platforms else "")
    r = llm_json(
        f"""Write social posts about this AI story. {_BRAND}

STORY
title: {title}
angle/hook: {hook or "(none)"}
summary: {(summary or "")[:900]}
source: {url or "(none)"}

Produce ONLY the requested platforms ({want}). Reply JSON only:
{{
  "linkedin": "<the full LinkedIn post, ready to paste, with line breaks and hashtags>",{single}
  "twitter": ["<tweet 1 (1/🧵 ...)>", "<tweet 2>", "<...>"]
}}""",
        system="You are a senior developer-brand social writer. Output valid JSON only.",
        station="writer",
        stage="social.generate",
    )
    return {"title": title,
            "linkedin": r.get("linkedin", "") if "linkedin" in platforms else "",
            "twitter": r.get("twitter", []) if "twitter" in platforms else [],
            "x_single": str(r.get("x_single") or "").strip() if "x_single" in platforms else ""}


def typefully_configured() -> bool:
    return bool(os.getenv("TYPEFULLY_API_KEY"))


# ---------------- Typefully (API v2, client in typefully.py) ----------------
# DRAFTS ONLY: `publish_at` is never sent, so nothing is scheduled or posted. You review and
# schedule inside Typefully.
X_IMAGES_PER_POST = 4  # carousel PNGs are spread 4 per tweet across the first tweets


def typefully_draft(linkedin: str = "", tweets: list[str] = None, pdf: Path = None,
                    images: list[Path] = None, title: str = "") -> dict:
    """Create ONE Typefully draft holding the LinkedIn post (+ carousel PDF) and the X thread
    (+ carousel PNGs). The text must pass the same checks as hand-written posts (length, hype
    words, blocked names). Without TYPEFULLY_API_KEY it is a dry run that returns what it would send."""
    from . import typefully as tf
    tweets, images = tweets or [], images or []
    problems = []
    if linkedin:
        problems += [f"linkedin {r}" for r in tf.check({"platform": "linkedin", "posts": [{"text": linkedin}]}, ROOT)]
    if tweets:
        problems += [f"x {r}" for r in tf.check({"platform": "x", "posts": [{"text": t} for t in tweets]}, ROOT)]
    if problems:
        return {"status": "blocked", "reason": "; ".join(problems)}

    def build(pdf_id=None, image_ids=()):
        platforms = {}
        if linkedin:
            post = {"text": linkedin}
            if pdf_id:
                post["media_ids"] = [pdf_id]
            platforms["linkedin"] = {"enabled": True, "posts": [post]}
        if tweets:
            posts = [{"text": t} for t in tweets]
            for i in range(0, len(image_ids), X_IMAGES_PER_POST):
                n = i // X_IMAGES_PER_POST
                if n < len(posts):
                    posts[n]["media_ids"] = list(image_ids[i:i + X_IMAGES_PER_POST])
            platforms["x"] = {"enabled": True, "posts": posts}
        return {"platforms": platforms, "draft_title": title[:100]}

    if not typefully_configured():
        return {"status": "dry_run", "reason": "set TYPEFULLY_API_KEY in .env",
                "would_create": build(pdf.name if pdf and linkedin else None,
                                      [p.name for p in images] if tweets else ())}
    try:
        sid = tf.social_set_id()
        pdf_id = tf.upload(sid, pdf) if pdf and linkedin else None
        image_ids = [tf.upload(sid, p) for p in images] if tweets else []
        draft = tf._call("POST", f"/social-sets/{sid}/drafts", build(pdf_id, image_ids))
        return {"status": "drafted", "id": draft.get("id"), "url": draft.get("private_url", "")}
    except Exception as e:
        return {"status": "error", "reason": str(e)[:300]}


def schedule_typefully(posts: list[str], platform: str = "linkedin") -> dict:
    """Dashboard button: one platform's copy to Typefully as a draft. Never schedules."""
    return typefully_draft(linkedin=posts[0]) if platform == "linkedin" else typefully_draft(tweets=posts)


# ---------------- one topic -> LinkedIn post + X thread + carousel ----------------

def package(slug: str = "", topic: str = "", carousel: bool = True, to_typefully: bool = False,
            log=print) -> dict:
    """Create once, publish many: draft both posts, render the carousel, save everything to
    output/social/<name>/, and (optionally) push it to Typefully as a single draft."""
    import re
    from . import carousel as car
    ctx = context_from_slug(slug) if slug else {"title": topic, "hook": "", "summary": topic, "url": ""}
    if not ctx.get("title"):
        raise ValueError("provide a slug or a topic")
    name = slug or re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:60]
    out_dir = ROOT / "output" / "social" / name
    out_dir.mkdir(parents=True, exist_ok=True)
    log(f"[social] {ctx['title']}")
    posts = generate(**ctx)
    (out_dir / "linkedin.md").write_text(posts["linkedin"])
    (out_dir / "x-thread.md").write_text("\n\n---\n\n".join(posts["twitter"]))
    files = {}
    if carousel:
        log("  carousel: outlining + rendering")
        files = car.render(car.outline(**ctx), out_dir)
    result = {"title": ctx["title"], "folder": str(out_dir), **posts,
              "carousel_pdf": str(files.get("pdf", "")),
              "carousel_images": [str(p) for p in files.get("images", [])]}
    if to_typefully:
        result["typefully"] = typefully_draft(posts["linkedin"], posts["twitter"],
                                              files.get("pdf"), files.get("images"), ctx["title"])
        log(f"  typefully: {result['typefully']['status']} {result['typefully'].get('url') or result['typefully'].get('reason', '')}")
    (out_dir / "package.json").write_text(json.dumps(result, indent=2, ensure_ascii=False))
    log(f"  saved to {out_dir}")
    return result


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="One topic -> LinkedIn post + X thread + carousel")
    ap.add_argument("slug", nargs="?", default="", help="a run slug (output/review/<slug>)")
    ap.add_argument("--topic", default="", help="or a raw topic")
    ap.add_argument("--no-carousel", action="store_true")
    ap.add_argument("--typefully", action="store_true", help="also create ONE Typefully draft (never scheduled)")
    a = ap.parse_args()
    package(a.slug, a.topic, carousel=not a.no_carousel, to_typefully=a.typefully)
