"""Carousel — turn a story into an 8-slide "paper" carousel: a PDF for LinkedIn (document
post) and 1080x1350 PNGs for X.

Same headless Chrome as screencap.py, so no new Python dependency: each slide is a small
HTML page -> `--screenshot` for the PNG, and all slides in one page -> `--print-to-pdf`.

Usage:
  python -m pipeline.carousel --topic "RAG or fine-tuning?" [--out DIR]
"""
import html
import json
import subprocess
import tempfile
from pathlib import Path

from .screencap import _chrome_bin
from .util import ROOT, llm_json

W, H = 1080, 1350
_FONTS = ROOT / "pipeline" / "ui" / "static" / "fonts"

_OUTLINE_PROMPT = """Plan an 8-slide LinkedIn/X carousel about this story.
{brand}

STORY
title: {title}
angle/hook: {hook}
summary: {summary}
source: {url}

Slide plan (exactly 8):
1. cover: a hook formula (wrong question / failure / number / contrarian / cost-risk).
2. setup: why the reader should care, one pain line + 2-3 bullets.
3-6. point: four numbered points, one idea each, 2-3 short bullets each (max 8 words a bullet).
7. recap: the four points in one line each (bullets).
8. close: the one takeaway answering the hook.
Every claim must come from the story; no invented numbers.

Reply JSON only:
{{
  "series": "<one of: Architecture in 60 | Plant Floor to Model | Sovereign AI Stack | Build Log | Architect's Take>",
  "eyebrow": "<cover kicker, 3-6 words, e.g. FOR ANYONE BUILDING WITH LLMs>",
  "slides": [
    {{"title": "<ink part, max 6 words>", "accent": "<orange part, max 4 words, may be empty>",
      "sub": "<one plain line, may be empty>", "bullets": ["<...>"]}}
  ]
}}"""

_SERIES_COLOR = {"Plant Floor to Model": "#5B7A99", "Sovereign AI Stack": "#4E8A5B",
                 "Build Log": "#7A5BA6", "Architect's Take": "#2B2A28"}

_CSS = """
@font-face{font-family:Inter;font-weight:400;src:url('%(f)s/inter-400.woff2')}
@font-face{font-family:Inter;font-weight:500;src:url('%(f)s/inter-500.woff2')}
@font-face{font-family:Inter;font-weight:700;src:url('%(f)s/inter-700.woff2')}
@font-face{font-family:Fraunces;font-weight:600;src:url('%(f)s/fraunces-600.woff2')}
@font-face{font-family:Fraunces;font-weight:900;src:url('%(f)s/fraunces-900.woff2')}
@page{size:%(w)dpx %(h)dpx;margin:0}
*{box-sizing:border-box;margin:0}
body{background:#F3F0E8;font-family:Inter,sans-serif;color:#2B2A28}
.s{width:%(w)dpx;height:%(h)dpx;padding:44px;page-break-after:always;overflow:hidden}
.c{height:100%%;background:#ECE8DE;border-radius:14px;padding:66px;display:flex;flex-direction:column}
.top,.foot{display:flex;justify-content:space-between;font-size:22px;letter-spacing:4px;color:#9A968C}
.top .k{color:%(series)s}
.body{flex:1;display:flex;flex-direction:column;justify-content:center}
.eyebrow{font-size:28px;letter-spacing:7px;color:#9A968C;margin-bottom:34px;text-transform:uppercase}
h1{font-family:Charter,Georgia,Fraunces,serif;font-weight:600;font-size:84px;line-height:1.08}
h1 .a{color:#D97757}
.n{font-family:Inter;font-weight:700;font-size:110px;color:#D97757;line-height:1;margin-bottom:22px}
.n small{font-size:40px;color:#9A968C;font-weight:500}
.sub{font-size:44px;color:#5C5A55;margin-top:40px;line-height:1.35}
ul{list-style:none;padding:0;margin-top:44px}
li{font-size:42px;line-height:1.35;padding:22px 0 22px 50px;border-bottom:2px solid #CFC9BB;position:relative}
li:before{content:'';position:absolute;left:4px;top:40px;width:20px;height:20px;border-radius:50%%;background:#D97757}
.box{margin-top:50px;background:#fff;border:4px solid #2B2A28;border-radius:14px;padding:46px 52px;
     font-size:44px;line-height:1.4;box-shadow:8px 8px 0 #CFC9BB}
.box .a{color:#D97757}
.foot{border-top:2px solid #CFC9BB;padding-top:30px;letter-spacing:0;font-size:28px}
.foot .r{color:#D97757;font-weight:500}
"""


def outline(title: str, hook: str = "", summary: str = "", url: str = "") -> dict:
    from .social import _BRAND
    r = llm_json(
        _OUTLINE_PROMPT.format(brand=_BRAND, title=title, hook=hook or "(none)",
                               summary=(summary or "")[:900], url=url or "(none)"),
        system="You are a senior B2B carousel designer and writer. Output valid JSON only.",
        station="writer", stage="carousel.outline")
    if len(r.get("slides", [])) != 8:
        raise ValueError(f"carousel outline needs 8 slides, got {len(r.get('slides', []))}")
    return r


def _slide(i: int, s: dict, o: dict) -> str:
    e = html.escape
    n = len(o["slides"])
    title = e(s.get("title", "")) + (f"<br><span class='a'>{e(s['accent'])}</span>" if s.get("accent") else "")
    bullets = "".join(f"<li>{e(b)}</li>" for b in s.get("bullets", []))
    if i == 0:
        body = (f"<div class='eyebrow'>{e(o.get('eyebrow', ''))}</div><h1>{title}</h1>"
                + (f"<div class='sub'>{e(s['sub'])}</div>" if s.get("sub") else ""))
    elif i == n - 1:
        body = (f"<h1>{title}</h1>" + (f"<div class='sub'>{e(s['sub'])}</div>" if s.get("sub") else "")
                + "<div class='box'>Follow <b>Santosh</b> for data &amp; AI architecture.<br>"
                  "<span class='a'>Architecture, not hype.</span></div>")
    else:
        num = f"<div class='n'>0{i - 1}<small>/04</small></div>" if 2 <= i <= 5 else ""
        body = (num + f"<h1>{title}</h1>"
                + (f"<div class='sub'>{e(s['sub'])}</div>" if s.get("sub") else "")
                + (f"<ul>{bullets}</ul>" if bullets else ""))
    right = "&#9851; Repost if useful" if i == n - 1 else "Swipe &rarr;"
    return (f"<div class='s'><div class='c'><div class='top'><span class='k'>{e(o.get('series', '').upper())}"
            f"</span><span>{i + 1}/{n}</span></div><div class='body'>{body}</div>"
            f"<div class='foot'><span>SANTOSH · DATA &amp; AI ARCHITECT</span><span class='r'>{right}</span></div>"
            f"</div></div>")


def _page(slides_html: str, o: dict) -> str:
    css = _CSS % {"f": _FONTS.as_uri(), "w": W, "h": H,
                  "series": _SERIES_COLOR.get(o.get("series", ""), "#9A968C")}
    return f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{css}</style></head><body>{slides_html}</body></html>"


def _chrome(*args: str) -> None:
    chrome = _chrome_bin()
    if not chrome:
        raise RuntimeError("headless Chrome not found — install Chrome or set CHROME_BIN in .env")
    subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-sandbox",
                    "--force-device-scale-factor=1", *args], capture_output=True, timeout=60, check=True)


def render(o: dict, out_dir: Path, name: str = "carousel") -> dict:
    """Render the outline to <out_dir>/<name>.pdf and <out_dir>/<name>-images/slide-NN.png."""
    out_dir = Path(out_dir)
    img_dir = out_dir / f"{name}-images"
    img_dir.mkdir(parents=True, exist_ok=True)
    slides = [_slide(i, s, o) for i, s in enumerate(o["slides"])]
    with tempfile.TemporaryDirectory() as tmp:
        pngs = []
        for i, s in enumerate(slides, 1):
            page = Path(tmp) / f"s{i}.html"
            page.write_text(_page(s, o))
            png = img_dir / f"slide-{i:02d}.png"
            _chrome(f"--window-size={W},{H}", f"--screenshot={png}", page.as_uri())
            pngs.append(png)
        doc = Path(tmp) / "all.html"
        doc.write_text(_page("".join(slides), o))
        pdf = out_dir / f"{name}.pdf"
        _chrome("--no-pdf-header-footer", f"--print-to-pdf={pdf}", doc.as_uri())
    (out_dir / f"{name}.json").write_text(json.dumps(o, indent=2))
    return {"pdf": pdf, "images": pngs}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", required=True)
    ap.add_argument("--out", default=str(ROOT / "output" / "social" / "carousel-test"))
    a = ap.parse_args()
    print(render(outline(a.topic, summary=a.topic), Path(a.out)))
