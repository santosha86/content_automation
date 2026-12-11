"""Daily topic brief: what is worth posting about today, for the personal brand.

Reuses the Strategist's sources (news feeds, Hacker News, Reddit, web search, GitHub trending)
and asks the writer model to pick the best few for LinkedIn and X. It only reads: it does not
mark stories as used, so the video pipeline's own topic history is untouched.

    python -m pipeline.brief            # writes output/briefs/<date>.md and .json
    python -m pipeline.brief --n 3

Titles and links always come from the source list, never from the model.
"""
import argparse
import json
import re
from datetime import date

from .util import ROOT, llm_json

BRIEF_DIR = ROOT / "output" / "briefs"
SERIES = ["Architecture in 60", "Plant Floor to Model", "Sovereign AI Stack", "Build Log", "Architect's Take"]
FORMATS = ["text", "thread", "carousel"]

# Stories about governments, courts and policy fights are dropped before the model sees them.
# Brand rule: no politics. Word match on the title, case ignored. Add words here as needed.
POLICY_WORDS = re.compile(r"\b(" + "|".join([
    "govt", "government", "governments", "white house", "congress", "senate", "senator", "parliament",
    "president", "minister", "election", "elections", "lawmakers", "legislation", "bill", "regulators?",
    "regulation", "ban", "bans", "banned", "lawsuit", "lawsuits", "sues?", "sued", "court", "judge",
    "antitrust", "export controls?", "tariffs?", "sanctions?", "lobby", "lobbying", "pentagon",
    "military", "trump", "biden", "democrats?", "republicans?", "eu ai act",
]) + r")\b", re.IGNORECASE)


def is_political(c: dict) -> bool:
    return bool(POLICY_WORDS.search(c.get("title") or ""))


def build(n: int = 5, candidates: list[dict] = None) -> dict:
    """Pick the n best topics. `candidates` is for tests; by default the Strategist gathers them."""
    from .social import _BRAND
    if candidates is None:
        from .strategist import gather_candidates
        candidates = gather_candidates()
    if not candidates:
        raise RuntimeError("No fresh stories found in any source. Check the network or config/feeds.yaml.")
    candidates = [c for c in candidates if not is_political(c)][:60]
    if not candidates:
        raise RuntimeError("Every fresh story was about politics or policy. Nothing to pick today.")
    listing = "\n".join(
        f"{i}. [{c.get('source', '')}] {c.get('title', '')} — {(c.get('summary') or '')[:200]}"
        + (f" (heat {c['heat']})" if c.get("heat") else "")
        for i, c in enumerate(candidates))
    r = llm_json(
        f"""Pick the {n} stories this person should post about today on LinkedIn and X.
{_BRAND}

Prefer: product launches from Anthropic, Google and Meta and how they work in practice;
industrial AI; self-hosted and sovereign AI; agents, RAG and evaluation; data platforms.
Skip: funding news, gossip, stock or market talk, anything about a single employer, and anything
about governments, laws, regulation, courts, elections or policy fights, even when AI is the subject.

STORIES
{listing}

For each pick give his angle: what an experienced architect would add that the news does not say.
Use only what the story line says. Do not add numbers or facts.
Reply JSON only:
{{"picks": [{{"index": <story number>, "series": "<one of: {' | '.join(SERIES)}>",
  "format": "<one of: {' | '.join(FORMATS)}>", "angle": "<one sentence>",
  "hook": "<first line of the post, max 12 words>", "why": "<one sentence: why today>"}}]}}""",
        system="You plan content for a personal brand. Output valid JSON only.",
        station="scout", stage="brief.pick")
    picks, used = [], set()
    for p in (r.get("picks") or []) if isinstance(r, dict) else []:
        try:
            i = int(p["index"])
        except (KeyError, TypeError, ValueError):
            continue
        if not 0 <= i < len(candidates) or i in used:
            continue
        used.add(i)
        c = candidates[i]
        picks.append({
            "title": c.get("title", ""), "url": c.get("url", ""), "source": c.get("source", ""),
            "heat": c.get("heat"),
            "series": p.get("series") if p.get("series") in SERIES else "Architect's Take",
            "format": p.get("format") if p.get("format") in FORMATS else "text",
            "angle": str(p.get("angle", "")), "hook": str(p.get("hook", "")), "why": str(p.get("why", "")),
        })
    return {"date": date.today().isoformat(), "considered": len(candidates), "picks": picks[:n]}


def to_markdown(b: dict) -> str:
    lines = [f"# Topic brief, {b['date']}", "",
             f"{len(b['picks'])} picks from {b['considered']} stories. Angles and hooks are drafts by the model: "
             "check each source before you post.", ""]
    for k, p in enumerate(b["picks"], 1):
        lines += [f"## {k}. {p['title']}",
                  f"- Source: {p['source']} {p['url']}" + (f" (heat {p['heat']})" if p.get("heat") else ""),
                  f"- Series: {p['series']} | Format: {p['format']}",
                  f"- Angle: {p['angle']}",
                  f"- Hook: {p['hook']}",
                  f"- Why today: {p['why']}",
                  f"- Make it: `make social TOPIC=\"{p['title'].replace(chr(34), chr(39))}\"`", ""]
    return "\n".join(lines)


def run(n: int = 5, candidates: list[dict] = None):
    b = build(n, candidates)
    BRIEF_DIR.mkdir(parents=True, exist_ok=True)
    (BRIEF_DIR / f"{b['date']}.json").write_text(json.dumps(b, indent=2, ensure_ascii=False))
    path = BRIEF_DIR / f"{b['date']}.md"
    path.write_text(to_markdown(b))
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Daily topic brief for LinkedIn and X.")
    ap.add_argument("--n", type=int, default=5)
    path = run(ap.parse_args().n)
    print(path.read_text())
    print(f"Saved to {path}")
