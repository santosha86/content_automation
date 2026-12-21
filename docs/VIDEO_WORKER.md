# Video worker: voice videos for contentos posts

contentos (Supabase `content_calendar`) is the record. This repo only makes the video.
Python does content and timing; Remotion (`remotion/`) only draws.

```
contentos: approved post, video_status = requested
   │ pipeline/video_worker.py
   ▼
content/videos/<content_id>/beats.json + script.md      video_status = scripted
   │ you record voice.m4a in that folder (or the app sets video_voice_url)
   ▼
pipeline/timing.py   faster-whisper word times -> beat start/end, bullet times -> timings.json
pipeline/motion.py   props.json -> npx remotion render VoiceShort -> video-motion.mp4
                     if Node or the render fails: slide video (PR 3 voicevideo if present, else ffmpeg)
   ▼
video_status = ready, video_url, video_kind (motion | slides)   or   failed + video_error
```

Contract: contentos migration `013_video_contract.sql` and `docs/VIDEO_CONTRACT.md` there.
The worker picks only rows with `approved_at` set and `video_status` in (requested, scripted).
It claims a row with a conditional update, so two runs never take the same row.
Nothing is posted: the contentos app attaches `video_url` to the Typefully draft.

## Test on your Mac (about 15 minutes)

1. Install the Remotion project (needs Node 18+; first render also downloads a headless Chrome):
   ```bash
   git checkout claude/project-thread-lndd00 && git pull
   make remotion-setup
   make test
   ```
2. Render without the database. Make a folder with a script and your voice:
   ```bash
   mkdir -p content/videos/test-rag
   # put a beats.json in it (shape below), then record yourself reading the "say" lines:
   # save as content/videos/test-rag/voice.m4a
   make video-motion VIDEO=test-rag
   open content/videos/test-rag/video-motion.mp4
   ```
   Check: each title changes on the word where you start that beat; bullets appear when you say them.
   `timings.json` lists any beat it could not find in your voice under `unaligned`.
3. Dry run against contentos (reads only). Add `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` to `.env`, then:
   ```bash
   make video-worker
   ```
   It lists approved posts with a video requested, writes their scripts locally, and prints
   the database writes it would make. No row changes.
4. When happy, the real run: `make video-worker ARGS="--write --upload"`. The mp4 goes to the
   private bucket `videos` and `video_url` gets a 7-day signed URL; the app re-signs it before
   sending to Typefully. Without `--upload`, `video_url` is a local path the app cannot use.

`beats.json` shape (the app may also store it in `video_beats`):
```json
{"title": "RAG or fine-tuning?", "series": "Architecture in 60",
 "beats": [{"say": "Spoken text for this beat.", "title": "Slide title", "accent": "orange words", "bullets": ["max 3"]}]}
```

## Retention rules in the template

`remotion/src/VoiceShort.tsx` follows the short-form research. Nothing changes in `beats.json`.

- **Hook in the first 1 to 2 s:** beat 1 is drawn big and complete from the first frame, with no
  fade-in, so the opening frame already shows the claim. Write beat 1's `title` (and `accent`) as
  the same words you say first.
- **A change every 2 to 4 s:** inside a beat the picture punches in or out every 3 s (`CUT_EVERY`),
  on top of the bullets appearing as you say them and the cut to each new beat.
- **Word-by-word captions:** up to 3 words at a time, a new chunk after a comma, full stop or
  pause; the spoken word turns orange and pops.
- **Loop ending:** with `motion.loop: true` (the default) there is no end card. After the voice,
  the silent opening picture plays for 0.5 s, so the last frame matches the first and a replay
  looks continuous. Put the call to action in your last spoken line. Set `loop: false` to get the
  old end card back.

## Known limits

- If the post text changed since its folder's script was written (edited and approved again), the
  worker moves the old script, voice and videos to `old-<time>/` in that folder and starts fresh.
  Nothing is deleted. If the post is edited or the request cancelled during a render, the finished
  video is not marked ready (the app has already cleared the request).
- One failing row (script, voice download, network) is logged and skipped; the others still run.
  The command then exits with an error so you notice.
- A row left in `rendering` (for example the Mac slept mid-render) stays there. Set it back to
  `scripted` in the app or SQL to retry. A `failed` row retries when the app sets `requested` again.
- Whisper needs its model on first run (downloaded by faster-whisper, as for the Shorts editor).
- Storage limit is 50 MB per file. My test render came out at about 0.12 MB per second, so about 15 MB for 2 minutes (estimate; real footage size depends on the slides).
- Footer and end-card text are in `config/settings.yaml` under `motion`.
