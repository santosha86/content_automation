"""Motion video: beats.json + voice + timings.json -> Remotion render, with a slide-video fallback.

    python -m pipeline.motion content/videos/<name>
        -> video-motion.mp4 (Remotion)   or   video.mp4 (fallback slides)

Python owns content and timing; Remotion (remotion/ folder) only draws. If Node, the Remotion
project or the render fails, the slide video is built instead: PR 3's voicevideo build when it
is installed, else a plain ffmpeg slide per beat timed to the voice.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .timing import build_timings, find_voice
from .util import ROOT, ffmpeg_bin, settings

REMOTION = ROOT / "remotion"
FPS, W, H = 30, 1080, 1920


def build_props(data: dict, timings: dict, voice_name: str) -> dict:
    brand = settings().get("motion", {})
    beats = []
    for b, t in zip(data["beats"], timings["beats"]):
        beats.append({"title": b.get("title", ""), "accent": b.get("accent", ""),
                      "bullets": (b.get("bullets") or [])[:3], "start": t["start"], "end": t["end"],
                      "bulletsAt": t["bullets_at"]})
    return {"title": data.get("title", ""), "series": data.get("series", ""),
            "handle": brand.get("handle", ""), "byline": brand.get("byline", ""),
            "endCard": brand.get("end_card", ""), "endCardSeconds": float(brand.get("end_card_seconds", 2.0)),
            "loop": bool(brand.get("loop", True)),
            "audioSrc": voice_name, "duration": timings["duration"], "beats": beats,
            "words": [{"w": w["w"], "start": w["start"], "end": w["end"]} for w in timings["words"]]}


def render_remotion(folder: Path, props: dict) -> Path:
    """npx remotion render with the job folder as public dir (so the voice file is a static file)."""
    if not shutil.which("npx"):
        raise RuntimeError("Node.js (npx) not found")
    if not (REMOTION / "node_modules").exists():
        raise RuntimeError("Remotion not installed: run make remotion-setup")
    props_file = folder / "props.json"
    props_file.write_text(json.dumps(props, indent=2))
    out = folder / "video-motion.mp4"
    cmd = ["npx", "remotion", "render", "src/index.ts", "VoiceShort", str(out.resolve()),
           f"--props={props_file.resolve()}", f"--public-dir={folder.resolve()}", "--log=error"]
    proc = subprocess.run(cmd, cwd=REMOTION, capture_output=True, text=True, timeout=1800)
    if proc.returncode != 0 or not out.exists():
        raise RuntimeError(f"Remotion render failed: {(proc.stderr or proc.stdout)[-1500:]}")
    return out


def _font() -> str:
    for p in ("/System/Library/Fonts/Supplemental/Georgia.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if Path(p).exists():
            return p
    raise RuntimeError("no font file found for the fallback slides")


def _wrap(text: str, width: int = 18) -> str:
    lines, cur = [], ""
    for w in text.split():
        if cur and len(cur) + len(w) + 1 > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return "\n".join(lines + [cur] if cur else lines)


def render_slides(folder: Path, data: dict, timings: dict, voice: Path) -> Path:
    """Fallback: PR 3's voicevideo build if present, else one ffmpeg text slide per beat, timed to the voice."""
    try:
        from . import voicevideo  # noqa: F401  (arrives with PR 3)
        return voicevideo.build(folder)
    except ImportError:
        pass
    out, font = folder / "video.mp4", _font()
    with tempfile.TemporaryDirectory() as tmp:
        parts = []
        for i, (b, t) in enumerate(zip(data["beats"], timings["beats"])):
            txt = Path(tmp) / f"t{i}.txt"
            txt.write_text(_wrap(" ".join(x for x in (b.get("title"), b.get("accent")) if x)))
            seg = Path(tmp) / f"s{i}.mp4"
            subprocess.run([ffmpeg_bin(), "-y", "-loglevel", "error", "-f", "lavfi",
                            "-i", f"color=c=0xF3F0E8:s={W}x{H}:r={FPS}", "-t", f"{max(t['end'] - t['start'], 0.1):.3f}",
                            "-vf", f"drawtext=fontfile='{font}':textfile='{txt}':fontsize=96:fontcolor=0x2B2A28:"
                                   f"line_spacing=24:x=110:y=(h-text_h)/2",
                            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(seg)],
                           check=True, capture_output=True, timeout=300)
            parts.append(f"file '{seg}'")
        listing = Path(tmp) / "list.txt"
        listing.write_text("\n".join(parts))
        subprocess.run([ffmpeg_bin(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                        "-i", str(voice), "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                        "-t", f"{timings['duration']:.3f}", "-movflags", "+faststart", str(out)],
                       check=True, capture_output=True, timeout=600)
    return out


def make_video(folder: Path, log=print) -> tuple[Path, str]:
    """Returns (video path, kind) with kind 'motion' or 'slides'."""
    folder = Path(folder)
    data = json.loads((folder / "beats.json").read_text())
    voice = find_voice(folder)
    if not voice:
        raise RuntimeError(f"No voice file in {folder}: record voice.m4a there first.")
    timings = build_timings(folder)
    if timings["unaligned"]:
        log(f"  beats not found in the voice (timed by word share): {timings['unaligned']}")
    try:
        return render_remotion(folder, build_props(data, timings, voice.name)), "motion"
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        log(f"  motion render skipped: {e}\n  building the slide video instead")
        return render_slides(folder, data, timings, voice), "slides"


if __name__ == "__main__":
    path, kind = make_video(Path(sys.argv[1]))
    print(f"{kind} video: {path}")
