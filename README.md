# Content Automation — Shorts/Reels Factory

Automated pipeline: AI news (RSS) → script → voiceover → b-roll → karaoke captions → finished 9:16 video in a review folder. One command per video, one manual step (your approval).

## Pipeline

```
scout → writer → voice → visuals → editor  → packager → reviewer → output/review/
 RSS     LLM    Kokoro   Pexels    ffmpeg    metadata    vision QA    YOU approve
                (local)            +whisper  (gate B checklist)
```

The **brain** lives in `config/`:
- `style_guide.md` — hook rules, emotional arc, structure (the Analyst agent will tune this in Phase 4)
- `feeds.yaml` — news sources
- `settings.yaml` — video/caption/voice/timing knobs
- `checklist.schema.json` + `reviewer-agent.prompt.md` — the QA gate contract graded by `pipeline/reviewer.py`

## Setup (one time)

Uses a **conda** environment (Python 3.11) at
`/Users/santosh_work/Work/Development/Environments/content_automation_env`, with
dependencies pinned in `requirements.txt`.

```bash
make setup          # creates the conda env, installs requirements.txt
cp .env.example .env
# edit .env: ANTHROPIC_API_KEY (required for quality), PEXELS_API_KEY
```

Then download the free local voice model (one-time, ~340MB, no account needed):

```bash
mkdir -p assets/models && cd assets/models
curl -sL -o kokoro-v1.0.onnx  https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx
curl -sL -o voices-v1.0.bin   https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
```

**Voice cost: $0.** Kokoro (open-source TTS) runs locally on your Mac and is the default —
no ElevenLabs subscription needed. `config/settings.yaml` → `voice.provider: kokoro`.
Switch to `elevenlabs` there (+ `ELEVENLABS_API_KEY` in `.env`) only if you later want
emotional audio-tag delivery via their paid API ($5/mo Starter tier is enough for 1/day).

Keyless fallbacks exist for every paid station: Ollama for scripts, macOS `say` for voice,
generated backgrounds for b-roll — the pipeline runs end-to-end with just `ANTHROPIC_API_KEY`
+ the free Kokoro model, no other spend required.

## Daily use

```bash
make video                          # scout picks today's best AI story
make video-topic TOPIC="..."        # you choose the topic
```

Output lands in `output/review/<date>-<slug>/` with the .mp4 and platform-ready `metadata.json` (YouTube title/description, IG caption, hashtags).

Optional: drop royalty-free .mp3 tracks in `assets/music/` for an automatic background bed.

## LinkedIn and X posts (via Typefully)

A week of text posts and carousels lives in `content/<week>/posts.yaml` with its PDFs and images.

```bash
make social-check WEEK=week-01     # checks every post, sends nothing
make social-drafts WEEK=week-01    # creates Typefully drafts for the posts that pass
```

- **Drafts only.** The code never sends a publish time, so nothing is scheduled or posted. You read each draft in Typefully and press Schedule.
- A post is blocked if it still has `[CONFIRM]`, is too long (X 280, LinkedIn 3000 characters), uses a hype word from the brand kit, or contains a name from `BRAND_BLOCKED_TERMS` in `.env` (put your employer and client names there).
- LinkedIn carousels go up as one PDF. X carousels go up as a thread, 4 images per post.
- Running it twice does not create duplicates (`state/typefully_sent.json`). An edited post is sent again as a new draft.
- Needs `TYPEFULLY_API_KEY` (API v2) in `.env`. Tests: `python -m unittest tests.test_typefully`.

## Dashboard

A local control panel — no terminal needed day-to-day.

```bash
make dashboard        # http://localhost:8420
```

- **Generate** — trigger a new video (Scout picks the topic, or type one in), watch the run's log live
- **Runs** — every video as a card: thumbnail, QA gate result, approval status
- **Review** — click a card to play the video, read the YouTube/Instagram copy, see the QA checklist gap-by-gap, and Approve/Reject
- **Config** — auto/manual switch per checkpoint (default: auto) and provider ladder per station
  (local free → free API credits → paid). Persists to `config/controls.yaml`.

## Text posts + carousels (LinkedIn / X)

```bash
make social TOPIC="RAG or fine-tuning?"                  # files only
make social TOPIC="RAG or fine-tuning?" ARGS=--typefully # + one Typefully draft
```

One topic (or a finished run's `SLUG=`) becomes a LinkedIn post, an X thread and an 8-slide
"paper" carousel, saved to `output/social/<name>/` (`linkedin.md`, `x-thread.md`,
`carousel.pdf` for a LinkedIn document post, `carousel-images/` for X). Rendering uses the
same headless Chrome as screencap (set `CHROME_BIN` if it isn't found).

With `--typefully` and `TYPEFULLY_API_KEY` (API v2) set, everything goes into **one
Typefully draft**: LinkedIn post + PDF, X thread + PNGs (4 per tweet). It is never
scheduled or posted; you review and schedule it in Typefully.

## Weekly flow: review once, posts go out by themselves

```bash
make week-plan                        # picks topics, writes the next 7 days to content/<date>/posts.yaml
make social-show WEEK=2026-12-14      # read every post with the time it will go out
make social-approve WEEK=2026-12-14   # approve all that pass the checks (or IDS=id1,id2)
make social-schedule WEEK=2026-12-14  # approved posts get their publish time in Typefully
```

- Times come from `config/schedule.yaml` (LinkedIn 16:00 on four weekdays, X at 10:00 and 17:00, Riyadh time). Reasons and sources: [docs/posting-schedule.md](docs/posting-schedule.md).
- Only approved posts are scheduled. Editing a post after approval cancels the approval.
- A post whose time has passed, or whose day has no free slot, is blocked, not sent late.
- "Publish now" is never used. Hot news: `make social TOPIC="..." ARGS=--typefully`, then schedule it in Typefully.
- Typefully publishes at the set time. The laptop does not need to be on after `social-schedule`.

## Voice videos (your voice, visuals made in code)

```bash
make video-script TOPIC="RAG or fine-tuning?" NOTES="facts and the source to use"
# read content/videos/<name>/script.md aloud, save the recording there as voice.m4a
make video-build VIDEO=<name>          # -> content/videos/<name>/video.mp4 (1080x1920)
```

One slide per beat of the script. Each slide stays for its share of the words, so read the script
as written. To post it, add an item to a week's `posts.yaml` with `media: [../videos/<name>/video.mp4]`;
it then goes through the same check, approve and schedule steps.

## Weekly learning

```bash
make learn-probe     # once: shows the field names Typefully returns
make learn           # output/learn/<date>.md: totals, best and weakest posts, best time slot
```

Read-only. It suggests, you decide. Field names are mapped in `config/analytics.yaml` because
Typefully's docs did not show them; the probe tells you if the mapping is right.

## Mac timer (optional)

`make timer-install` adds a weekly job (Saturdays 08:00) that plans the week and puts plain drafts
in Typefully. It never approves or schedules. `make timer-remove` deletes it.

## Daily topic brief

```bash
make brief        # output/briefs/<date>.md: 5 topics with angle, hook, format and source link
```

It reads the same sources as the video Strategist (news feeds, Hacker News, Reddit, web search,
GitHub trending) and picks for the personal brand. Titles and links come from the sources, not
from the model. It does not change the video pipeline's topic history. Each pick ends with the
`make social TOPIC="..."` line that turns it into a post, a thread and a carousel.

`make social-list STATUS=scheduled` shows what is waiting in Typefully; `STATUS=published` shows what went out.

## Engagement replies

A Chrome extension in `engagement/` scans the LinkedIn or X tab you are on, drafts replies to posts from the accounts in `engagement/accounts.json`, and shows each post beside its draft for you to edit and approve. See [engagement/README.md](engagement/README.md).

## Roadmap

See the [Project Scope](https://claude.ai/code/artifact/46a0f7dc-6f98-4ebc-949b-8873beab5591) and [Delivery Plan](https://claude.ai/code/artifact/970c5149-11c0-4847-84f5-37c05b1eaddf) documents for the full picture. The Director's contract lives in `config/storyboard.schema.json`; content judgment lives in `.claude/skills/viral-shorts-strategy/`.

- **Done**: repo + env + config-as-brain · one-command QA-gated video · dashboard · Config page + provider ladder + storyboard schema + strategy skill
- **Done — Phase A (Director core)**: Strategist (Tavily + GitHub-trending + ai_news lanes, top-3 ranked) · Hook Smith (3 distinct-formula variants) · Writer+Critic loop (graded against the retention structure) · Director (storyboard validated against the schema, retry-until-valid) · checkpoint pause/resume plumbing + dashboard choice UI · eval harness + blind-A/B Evals tab (ollama vs anthropic per station). Run `make plan` for a storyboard, `make eval` for a benchmark.
- **Phase A add-on — open**: competitor scan in the Strategist (search YouTube for existing shorts on the picked story → skip saturated angles, feed the gap to the Hook Smith) *(adopted from Manus Wide Research)*
- **Phase B — in progress**: storyboard now renders end-to-end via `python -m pipeline.run --storyboard PATH` (adapter maps beats→segments + generates platform metadata). Still to craft: `must_show` proof b-roll relevance, FLUX local image gen for `generated_image` beats, split-screen/zoom layouts, background music by mood, branded end-card (the three Gate B gaps a storyboard render currently flags), genre pacing presets — storyboard mood → cut rhythm + camera energy *(adopted from Higgsfield Cinema Studio)*
- **Phase C**: publisher — YouTube Data API + Instagram Graph API, scheduled daily run; repurposing station — every storyboard also drafts a LinkedIn post + X thread via Typefully *(adopted from Manus multi-format)*
- **Phase D**: your cloned voice, local-only (Chatterbox, per-emotion reference clips); avatar evaluation; trained visual identity for any recurring presenter/mascot — local FLUX LoRA from reference photos *(adopted from Higgsfield Soul ID)*
- **Phase E**: analytics loop — Analyst agent (Fable 5) reads YT/IG metrics, proposes `style_guide.md` edits, A/B tests hooks; channel memory — covered topics/claims/entities store for follow-ups, callbacks, and no repeats *(adopted from AirOps Knowledge Base)*
