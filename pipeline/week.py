"""Weekly planner: fill the next days with posts, ready for one review.

    python -m pipeline.week                 # next 7 days -> content/<first-date>/posts.yaml
    python -m pipeline.week --days 4
    python -m pipeline.week --drafts        # also plain drafts in Typefully (no publish time)

One topic per day, picked by the daily brief. Each topic becomes a LinkedIn post (on the
LinkedIn days in config/schedule.yaml) and an X thread (on the X days). Nothing is sent from
here. Next steps are yours: read (--show), approve (--approve), then --schedule.
"""
import argparse
from datetime import date, timedelta
from pathlib import Path

import yaml

from . import brief, carousel, social
from .typefully import DAYS, schedule_cfg
from .util import ROOT

CONTENT = ROOT / "content"


class _Block(str):
    pass


yaml.add_representer(_Block, lambda d, v: d.represent_scalar("tag:yaml.org,2002:str", v, style="|"),
                     Dumper=yaml.SafeDumper)


def build(days: int = 7, start: date = None, picks: list[dict] = None, log=print) -> Path:
    """`start` defaults to tomorrow. `picks` is for tests; by default the brief picks topics."""
    cfg = schedule_cfg()
    start = start or date.today() + timedelta(days=1)
    dates = [start + timedelta(days=i) for i in range(days)]
    wanted = [d for d in dates
              if DAYS[d.weekday()] in cfg["plan"]["linkedin"] or DAYS[d.weekday()] in cfg["plan"]["x"]]
    if picks is None:
        picks = brief.build(len(wanted))["picks"]
    items = []
    folder = CONTENT / f"{start:%Y-%m-%d}"
    if (folder / "posts.yaml").exists():
        raise RuntimeError(f"{folder.name} is already planned. Delete that folder to plan it again "
                           "(this protects your edits and approvals).")
    for d, pick in zip(wanted, picks):
        day = DAYS[d.weekday()]
        log(f"[week] {d} {day}: {pick['title']}")
        platforms = [p for p, key in (("linkedin", "linkedin"), ("twitter", "x"), ("x_single", "x_single"))
                     if day in (cfg["plan"].get(key) or [])]
        posts = social.generate(pick["title"], hook=pick.get("hook", ""),
                                summary=f"{pick.get('angle', '')} {pick.get('why', '')}".strip(),
                                url=pick.get("url", ""), platforms=platforms)
        common = {"day": day, "date": d, "topic": pick["title"], "source": pick.get("url", "")}
        car = ""
        if day == cfg["plan"].get("carousel") and posts.get("linkedin"):
            try:
                car = f"{d:%m%d}-carousel"
                carousel.render(carousel.outline(pick["title"], pick.get("hook", ""), pick.get("angle", ""),
                                                 pick.get("url", "")), folder, name=car)
            except Exception as e:      # a failed carousel must not cost the whole week
                log(f"[week] carousel skipped ({str(e)[:120]}): this day stays text only")
                car = ""
        if posts.get("linkedin"):
            post = {"text": _Block(posts["linkedin"].strip() + "\n")}
            if car:
                post["media"] = [f"{car}.pdf"]
            items.append({"id": f"{d:%m%d}-li", "platform": "linkedin", **common,
                          **({"doc_title": pick["title"][:80]} if car else {}), "posts": [post]})
        if posts.get("twitter"):
            thread = [{"text": _Block(t.strip() + "\n")} for t in posts["twitter"] if t.strip()]
            if car and thread:
                if len(thread) < 2:
                    thread.append({"text": "Slides 5 to 8."})
                thread[0]["media"] = [f"{car}-images/slide-0[1-4].png"]
                thread[1]["media"] = [f"{car}-images/slide-0[5-8].png"]
            n_slots = len(cfg["slots"]["x"].get(day, []))
            items.append({"id": f"{d:%m%d}-x", "platform": "x", **common,
                          "at": f"{d} {cfg['slots']['x'][day][-1]}" if n_slots else None, "posts": thread})
        single = posts.get("x_single", "")
        x_slots = cfg["slots"]["x"].get(day, [])
        first_tweet = (posts.get("twitter") or [""])[0].strip()
        if single and len(x_slots) >= 2 and single.strip() != first_tweet:
            # The first X slot of the day; the thread keeps the last one.
            items.append({"id": f"{d:%m%d}-xs", "platform": "x", **common,
                          "at": f"{d} {x_slots[0]}", "posts": [{"text": _Block(single.strip() + "\n")}]})
        elif single:
            log(f"[week] {d} {day}: short X post skipped (no free X slot, or same as the thread opener)")
    if not items:
        raise RuntimeError("Nothing planned: no topics, or no plan days in this period.")
    folder.mkdir(parents=True, exist_ok=True)
    head = ("# Planned by `make week-plan`. Text is a model draft: read every post and check its source.\n"
            "# Edit freely. Then: --show, --approve all (or ids), --schedule.\n")
    body = yaml.safe_dump({"week": f"{start:%Y-%m-%d}", "start": start, "items": items},
                          sort_keys=False, allow_unicode=True, width=1000)
    (folder / "posts.yaml").write_text(head + body)
    if len(picks) < len(wanted):
        log(f"[week] only {len(picks)} topics for {len(wanted)} days: the last days are empty")
    return folder


def main(days: int = 7, drafts: bool = False) -> Path:
    folder = build(days)
    rel = folder.relative_to(ROOT) if folder.is_relative_to(ROOT) else folder
    if drafts:
        from . import typefully
        try:
            typefully.run(folder, send=True)
        except RuntimeError as e:
            print(f"Drafts not sent: {e}")
    print(f"\nSaved to {rel}/posts.yaml\nRead:     python -m pipeline.typefully {rel} --show\n"
          f"Approve:  python -m pipeline.typefully {rel} --approve all\n"
          f"Schedule: python -m pipeline.typefully {rel} --schedule")
    return folder


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Plan the next days of LinkedIn and X posts.")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--drafts", action="store_true",
                    help="also put the posts in Typefully as plain drafts, to read on the phone")
    a = ap.parse_args()
    try:
        main(a.days, a.drafts)
    except RuntimeError as e:
        raise SystemExit(f"Stopped: {e}")
