"""Weekly planner: fill the next days with posts, ready for one review.

    python -m pipeline.week                 # next 7 days -> content/<first-date>/posts.yaml
    python -m pipeline.week --days 4

One topic per day, picked by the daily brief. Each topic becomes a LinkedIn post (on the
LinkedIn days in config/schedule.yaml) and an X thread (on the X days). Nothing is sent from
here. Next steps are yours: read (--show), approve (--approve), then --schedule.
"""
import argparse
from datetime import date, timedelta
from pathlib import Path

import yaml

from . import brief, social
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
    for d, pick in zip(wanted, picks):
        day = DAYS[d.weekday()]
        log(f"[week] {d} {day}: {pick['title']}")
        platforms = [p for p, key in (("linkedin", "linkedin"), ("twitter", "x")) if day in cfg["plan"][key]]
        posts = social.generate(pick["title"], hook=pick.get("hook", ""),
                                summary=f"{pick.get('angle', '')} {pick.get('why', '')}".strip(),
                                url=pick.get("url", ""), platforms=platforms)
        common = {"day": day, "date": d, "topic": pick["title"], "source": pick.get("url", "")}
        if posts.get("linkedin"):
            items.append({"id": f"{d:%m%d}-li", "platform": "linkedin", **common,
                          "posts": [{"text": _Block(posts["linkedin"].strip() + "\n")}]})
        if posts.get("twitter"):
            thread = [{"text": _Block(t.strip() + "\n")} for t in posts["twitter"] if t.strip()]
            n_slots = len(cfg["slots"]["x"].get(day, []))
            items.append({"id": f"{d:%m%d}-x", "platform": "x", **common,
                          "at": f"{d} {cfg['slots']['x'][day][-1]}" if n_slots else None, "posts": thread})
    if not items:
        raise RuntimeError("Nothing planned: no topics, or no plan days in this period.")
    folder = CONTENT / f"{start:%Y-%m-%d}"
    folder.mkdir(parents=True, exist_ok=True)
    head = ("# Planned by `make week-plan`. Text is a model draft: read every post and check its source.\n"
            "# Edit freely. Then: --show, --approve all (or ids), --schedule.\n")
    body = yaml.safe_dump({"week": f"{start:%Y-%m-%d}", "start": start, "items": items},
                          sort_keys=False, allow_unicode=True, width=1000)
    (folder / "posts.yaml").write_text(head + body)
    if len(picks) < len(wanted):
        log(f"[week] only {len(picks)} topics for {len(wanted)} days: the last days are empty")
    return folder


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Plan the next days of LinkedIn and X posts.")
    ap.add_argument("--days", type=int, default=7)
    folder = build(ap.parse_args().days)
    rel = folder.relative_to(ROOT)
    print(f"\nSaved to {rel}/posts.yaml\nRead:     python -m pipeline.typefully {rel} --show\n"
          f"Approve:  python -m pipeline.typefully {rel} --approve all\n"
          f"Schedule: python -m pipeline.typefully {rel} --schedule")
