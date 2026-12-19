"""Timing: place each beat of a voice video on the real recording.

    python -m pipeline.timing content/videos/<name>
        -> content/videos/<name>/timings.json

faster-whisper gives word times for voice.*; each beat's `say` text is aligned to those words
(fuzzy, so small reading changes are fine). A beat that cannot be aligned gets a word-count
share of the gap around it, and is listed in `unaligned`. Bullets get the time of the first
spoken word they share with the voice, else they are spread over the beat.
"""
import difflib
import json
import re
import sys
from pathlib import Path

AUDIO = (".m4a", ".mp3", ".wav", ".aac")


def _norm(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower().replace("'", ""))


def find_voice(folder: Path) -> Path | None:
    return next((p for p in sorted(Path(folder).iterdir())
                 if p.stem == "voice" and p.suffix.lower() in AUDIO), None)


def transcribe(voice: Path) -> list[dict]:
    """Word timestamps [{w, start, end}] from faster-whisper (same model setup as editor.py)."""
    from .editor import _transcribe_words
    return [{"w": w["word"], "start": round(w["start"], 3), "end": round(w["end"], 3)}
            for w in _transcribe_words(voice) if w["word"]]


def align(beats: list[dict], words: list[dict], total: float) -> dict:
    """Beat start/end seconds from word times. Returns {beats: [{start, end, bullets_at}], unaligned: [i]}."""
    spoken = [(_norm(w["w"]) or [""])[0] for w in words]
    script, owner = [], []
    for i, b in enumerate(beats):
        toks = _norm(b.get("say", ""))
        script += toks
        owner += [i] * len(toks)
    first = [None] * len(beats)        # first spoken-word index matched per beat
    mapping = {}                       # script token index -> spoken word index
    sm = difflib.SequenceMatcher(None, script, spoken, autojunk=False)
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            si, wi = blk.a + k, blk.b + k
            mapping[si] = wi
            b = owner[si]
            if first[b] is None or wi < first[b]:
                first[b] = wi
    # a beat counts as aligned only if enough of its words were heard (guards stray matches)
    counts = [0] * len(beats)
    for si in mapping:
        counts[owner[si]] += 1
    sizes = [max(len(_norm(b.get("say", ""))), 1) for b in beats]
    starts = [None] * len(beats)
    for i in range(len(beats)):
        if first[i] is not None and counts[i] >= max(2, sizes[i] * 0.3):
            starts[i] = 0.0 if i == 0 else words[first[i]]["start"]
    starts[0] = 0.0
    # keep starts increasing; drop any that break the order
    last = -1.0
    for i in range(len(beats)):
        if starts[i] is not None:
            if starts[i] <= last:
                starts[i] = None
            else:
                last = starts[i]
    unaligned = [i for i in range(1, len(beats)) if starts[i] is None]
    # fill gaps by word-count share between the nearest known boundaries
    i = 1
    while i < len(beats):
        if starts[i] is not None:
            i += 1
            continue
        j = i
        while j < len(beats) and starts[j] is None:
            j += 1
        lo = starts[i - 1]                       # beats i-1 .. j-1 share [lo, hi]
        hi = starts[j] if j < len(beats) else total
        span = sizes[i - 1:j]
        for k in range(i, j):
            starts[k] = round(lo + (hi - lo) * sum(span[:k - i + 1]) / sum(span), 3)
        i = j
    out = []
    for i, b in enumerate(beats):
        start = starts[i]
        end = starts[i + 1] if i + 1 < len(beats) else total
        out.append({"start": round(start, 3), "end": round(end, 3),
                    "bullets_at": _bullets_at(b, start, end, words, mapping, script, owner, i)})
    return {"beats": out, "unaligned": unaligned}


def _bullets_at(beat, start, end, words, mapping, script, owner, i) -> list[float]:
    bullets = (beat.get("bullets") or [])[:3]
    heard = {}                          # word text -> first time heard inside this beat
    for si, wi in mapping.items():
        if owner[si] == i and start <= words[wi]["start"] < end:
            heard.setdefault(script[si], words[wi]["start"])
    times, prev = [], start
    for n, text in enumerate(bullets):
        even = start + (end - start) * (n + 1) / (len(bullets) + 1)
        hit = [heard[t] for t in _norm(text) if t in heard and heard[t] >= prev and len(t) > 3]
        t = hit[0] if hit else max(even, prev)          # first of its words that is heard
        times.append(round(t, 3))
        prev = t
    return times


def build_timings(folder: Path) -> dict:
    from .util import media_duration
    folder = Path(folder)
    data = json.loads((folder / "beats.json").read_text())
    voice = find_voice(folder)
    if not voice:
        raise RuntimeError(f"No voice file in {folder} (voice.m4a, .mp3, .wav or .aac).")
    total = round(media_duration(voice), 3)
    words = transcribe(voice)
    result = {"duration": total, "voice": voice.name, "words": words, **align(data["beats"], words, total)}
    (folder / "timings.json").write_text(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    t = build_timings(Path(sys.argv[1]))
    print(f"{len(t['words'])} words, {len(t['beats'])} beats, unaligned: {t['unaligned'] or 'none'}")
