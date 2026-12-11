"""Voice video: Claude writes the script, Santosh records the voice, code builds the visuals.

    python -m pipeline.voicevideo script --topic "RAG or fine-tuning?"
        -> content/videos/<name>/script.md   (read this aloud, one take, about 1 to 2 minutes)
    # record your voice and save it in that folder as voice.m4a (or .mp3 / .wav)
    python -m pipeline.voicevideo build content/videos/<name>
        -> content/videos/<name>/video.mp4   (1080x1920, your voice, one slide per beat)

Slides are drawn with headless Chrome (same as the carousel) and joined with ffmpeg. Each slide
stays on screen for a share of the recording equal to its share of the script's words, so read
the script as written. No new dependency. This does not use or change the Shorts pipeline.
"""
import argparse
import html
import json
import re
import subprocess
import tempfile
from pathlib import Path

from .carousel import _FONTS, _chrome
from .util import ROOT, ffmpeg_bin, llm_json, media_duration

VIDEOS = ROOT / "content" / "videos"
W, H, FPS = 1080, 1920, 30
AUDIO = (".m4a", ".mp3", ".wav", ".aac")

_PROMPT = """Write a script for a 60 to 120 second vertical video that this person will read aloud.
{brand}

TOPIC: {topic}
NOTES: {notes}

Rules:
- 6 to 9 beats. Beat 1 is the hook (a hook formula, no greeting, no name). The last beat is the
  one takeaway plus "Follow for the next one."
- `say` is what he reads: spoken language, short sentences, 15 to 40 words per beat, 170 to 280
  words in total. No numbers or facts that are not in the topic or notes.
- The slide shows a few words only: it supports the voice, it does not repeat it.
Reply JSON only:
{{"title": "<video title, max 60 characters>", "series": "<Architecture in 60 | Plant Floor to Model | Sovereign AI Stack | Build Log | Architect's Take>",
  "beats": [{{"say": "<spoken text>", "title": "<slide title, max 6 words>", "accent": "<orange words, max 4, may be empty>",
             "bullets": ["<max 3 bullets, max 6 words each, may be empty>"]}}]}}"""

_CSS = """
@font-face{font-family:Inter;font-weight:400;src:url('%(f)s/inter-400.woff2')}
@font-face{font-family:Inter;font-weight:700;src:url('%(f)s/inter-700.woff2')}
@font-face{font-family:Fraunces;font-weight:600;src:url('%(f)s/fraunces-600.woff2')}
*{box-sizing:border-box;margin:0}
body{width:%(w)dpx;height:%(h)dpx;background:#F3F0E8;font-family:Inter,sans-serif;color:#2B2A28;padding:56px}
.c{height:100%%;background:#ECE8DE;border-radius:18px;padding:84px 76px;display:flex;flex-direction:column}
.top,.foot{display:flex;justify-content:space-between;font-size:28px;letter-spacing:5px;color:#9A968C}
.body{flex:1;display:flex;flex-direction:column;justify-content:center}
.n{font-weight:700;font-size:150px;color:#D97757;line-height:1;margin-bottom:30px}
.n small{font-size:52px;color:#9A968C;font-weight:400}
h1{font-family:Charter,Georgia,Fraunces,serif;font-weight:600;font-size:104px;line-height:1.1}
h1 .a{color:#D97757}
ul{list-style:none;padding:0;margin-top:64px}
li{font-size:54px;line-height:1.3;padding:30px 0 30px 62px;border-bottom:2px solid #CFC9BB;position:relative}
li:before{content:'';position:absolute;left:4px;top:52px;width:24px;height:24px;border-radius:50%%;background:#D97757}
.foot{border-top:2px solid #CFC9BB;padding-top:36px;letter-spacing:0;font-size:28px;white-space:nowrap}
"""


def _name(topic: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:60]


def write_script(topic: str, notes: str = "") -> Path:
    from .social import _BRAND
    r = llm_json(_PROMPT.format(brand=_BRAND, topic=topic, notes=notes or "(none)"),
                 system="You write short spoken video scripts. Output valid JSON only.",
                 station="writer", stage="voicevideo.script")
    beats = [b for b in (r.get("beats") or []) if isinstance(b, dict) and (b.get("say") or "").strip()]
    if len(beats) < 3:
        raise ValueError(f"script needs at least 3 beats, got {len(beats)}")
    folder = VIDEOS / _name(topic)
    folder.mkdir(parents=True, exist_ok=True)
    data = {"topic": topic, "title": r.get("title") or topic, "series": r.get("series", ""), "beats": beats}
    (folder / "beats.json").write_text(json.dumps(data, indent=2, ensure_ascii=False))
    words = sum(len(b["say"].split()) for b in beats)
    lines = [f"# {data['title']}", "",
             f"About {words} words, roughly {round(words / 150 * 60)} seconds at a calm pace. Model draft: change any "
             "line that is not how you would say it, in beats.json too (the slides follow that file).", "",
             "Record in one take, with a short pause between beats. Save as voice.m4a in this folder.", ""]
    for i, b in enumerate(beats, 1):
        lines += [f"**{i}.** {b['say'].strip()}", ""]
    (folder / "script.md").write_text("\n".join(lines))
    return folder


def _slide(i: int, b: dict, data: dict) -> str:
    e, n = html.escape, len(data["beats"])
    title = e(b.get("title", "")) + (f"<br><span class='a'>{e(b['accent'])}</span>" if b.get("accent") else "")
    bullets = "".join(f"<li>{e(x)}</li>" for x in (b.get("bullets") or [])[:3])
    num = f"<div class='n'>{i:02d}<small>/{n - 2:02d}</small></div>" if 0 < i < n - 1 else ""
    css = _CSS % {"f": _FONTS.as_uri(), "w": W, "h": H}
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{css}</style></head><body><div class='c'>"
            f"<div class='top'><span>{e(data.get('series', '').upper())}</span><span>{i + 1}/{n}</span></div>"
            f"<div class='body'>{num}<h1>{title}</h1>{f'<ul>{bullets}</ul>' if bullets else ''}</div>"
            f"<div class='foot'><span>SANTOSH · DATA &amp; AI ARCHITECT</span><span>Architecture, not hype.</span></div>"
            f"</div></body></html>")


def durations(beats: list[dict], total: float) -> list[float]:
    """Seconds per beat: its share of the spoken words, at least 1.5 s each."""
    words = [max(len((b.get("say") or "").split()), 1) for b in beats]
    floor = min(1.5, total / len(words))
    rest = total - floor * len(words)
    return [round(floor + rest * w / sum(words), 3) for w in words]


def build(folder: Path) -> Path:
    folder = Path(folder)
    data = json.loads((folder / "beats.json").read_text())
    voice = next((p for p in sorted(folder.iterdir()) if p.stem == "voice" and p.suffix.lower() in AUDIO), None)
    if not voice:
        raise RuntimeError(f"Record your voice and save it as {folder}/voice.m4a first.")
    total = media_duration(voice)
    secs = durations(data["beats"], total)
    slides = folder / "slides"
    slides.mkdir(exist_ok=True)
    out = folder / "video.mp4"
    with tempfile.TemporaryDirectory() as tmp:
        lines = []
        for i, (b, s) in enumerate(zip(data["beats"], secs)):
            page = Path(tmp) / f"s{i}.html"
            page.write_text(_slide(i, b, data))
            png = slides / f"slide-{i + 1:02d}.png"
            _chrome(f"--window-size={W},{H}", f"--screenshot={png}", page.as_uri())
            lines += [f"file '{png.resolve()}'", f"duration {s}"]
        lines.append(lines[-2])          # the concat format needs the last image named twice
        listing = Path(tmp) / "list.txt"
        listing.write_text("\n".join(lines))
        subprocess.run([ffmpeg_bin(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                        "-i", str(voice), "-vf", f"fps={FPS},format=yuv420p", "-c:v", "libx264", "-preset", "veryfast",
                        "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}", "-movflags", "+faststart", str(out)],
                       check=True, capture_output=True, timeout=600)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Script -> your voice -> video.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("script")
    s.add_argument("--topic", required=True)
    s.add_argument("--notes", default="", help="facts and the source to use")
    b = sub.add_parser("build")
    b.add_argument("folder", type=Path)
    a = ap.parse_args()
    try:
        if a.cmd == "script":
            f = write_script(a.topic, a.notes)
            print((f / "script.md").read_text())
            print(f"Saved in {f.relative_to(ROOT)}. Record voice.m4a there, then: python -m pipeline.voicevideo build {f.relative_to(ROOT)}")
        else:
            print(f"Video: {build(a.folder)}")
    except (RuntimeError, ValueError) as e:
        raise SystemExit(f"Stopped: {e}")
