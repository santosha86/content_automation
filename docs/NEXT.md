# Idea 7: state and remaining work (11 Dec 2026)

For the next session (any model). Read `CLAUDE.md` first. All commands are in `README.md`.

## Built and tested without live services (73 tests)
| Part | Files | How it was tested |
|---|---|---|
| Typefully client, checks, drafts | `pipeline/typefully.py` | Fake API |
| Approve once, schedule at set times | `pipeline/typefully.py`, `config/schedule.yaml` | Fake API, fixed clock |
| Weekly planner, Wednesday carousel | `pipeline/week.py` | Stubbed topics and model, real Chrome render |
| Daily brief | `pipeline/brief.py` | Stubbed sources and model |
| Topic to post, thread, carousel | `pipeline/social.py`, `pipeline/carousel.py` | Stubbed model, real Chrome render |
| Voice video | `pipeline/voicevideo.py` | Stubbed model, generated tone as voice, real Chrome and ffmpeg |
| Weekly learning | `pipeline/learn.py`, `config/analytics.yaml` | Synthetic numbers |
| Mac timer | `scripts/mac_timer.py` | Plist content only |
| Reply extension | `engagement/` | Chrome with stand-in LinkedIn and X pages |
| Dashboard Social button | `pipeline/ui/` | Chrome with a fake backend |

## Live checks, in this order (none done yet)
1. `.env`: `TYPEFULLY_API_KEY` (v2), `BRAND_BLOCKED_TERMS`, a model key.
2. `make social-drafts WEEK=week-01 ARGS="--only mon-x-1"`: one draft appears in Typefully.
3. `make social-drafts WEEK=week-01 ARGS="--only tue-li-carousel-1"`: PDF shows as a LinkedIn carousel in the Typefully preview. Not confirmed by Typefully's API docs.
4. `make social-approve WEEK=week-01 IDS=mon-x-1`, then `make social-schedule WEEK=week-01`: the draft shows the right time in Typefully. Cancel it there if you do not want it to go out.
5. `make brief`, then `make week-plan DAYS=2`: real sources and real model. Judge the writing quality here.
6. Reply extension on the real X and LinkedIn pages: Scan shows posts.
7. `make learn-probe` after the first posts are out: fix `config/analytics.yaml` if it says "Not mapped yet".
8. `make video` once: the old Shorts pipeline still works.
9. `make timer-install` on the Mac, check `state/week-timer.log` after the first Saturday.

## Known limits
- Voice video: slide timing follows word counts, not the actual speech. Good enough when the script is read as written.
- Voice video: still slides, no motion.
- Planner writes one topic per day: LinkedIn post, X thread (17:00) and short X post (10:00). The short post comes from the same model call, so it may echo the thread; judge this at the first real `make week-plan`.
- Weekly learning reports. It does not change the schedule or the topics by itself.
- Approval is a command on the laptop. Away from the laptop: read the drafts in Typefully and schedule them there by hand.
- LinkedIn document title cannot be set through the API as far as found. It is in the draft title.

## Remaining work, with the intended design
| # | Work | Design | Needs |
|---|---|---|---|
| 1 | Exact voice sync | Run faster-whisper (already in requirements, used by `editor.py`) on `voice.m4a`, match beat boundaries to word timestamps, replace `durations()` | Mac, not testable in a cloud session without the model |
| 2 | Motion in voice videos (Remotion) | Keep `beats.json` as the contract. A Remotion project reads it and renders the same beats with animation. Samples are in New-ideas `07-personal-brand-engine/samples/remotion-source` | npm access |
| 3 | ~~Short single X posts for the 10:00 slot~~ | Done 11 Dec: `x_single` in the same model call, at the first X slot | Judge quality at the first live `make week-plan` |
| 4 | Learning feeds planning | After 3 to 4 weeks of numbers: pass the best posts' topics and hooks from `learn.report` into the `brief.py` prompt | Real numbers |
| 5 | Video publishing | Voice videos to LinkedIn and X through a `posts.yaml` item with `media`. YouTube Shorts and Instagram through the existing `publisher.py` (dry run by default) | Live check 2 first |
| 6 | ~~Old pipeline model defaults~~ | Done 11 Dec: `config/pricing.yaml` has the 5.5 models and a corrected Sonnet 5 price; `.env.example` suggests `claude-sonnet-5-5`. Code defaults unchanged (Sonnet 5 is still listed by Anthropic). Your own `.env` decides the model: change `LLM_MODEL` there yourself | One live run with the new model |
| 7 | Reddit, Instagram, WhatsApp | In scope later (handover). Not designed |  |
| 8 | Engine data in Supabase | Parked. Only useful for cloud runs when the laptop is off |  |
| 9 | SIGNAL end card in the Shorts pipeline | Decide: keep as a separate faceless channel or switch to the personal brand |  |
