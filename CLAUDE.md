# Rules for every Claude session in this repo

This repo is Santosh's content engine. Goal: personal brand and social media presence first.

## Rules (never break)
- Nothing is posted without Santosh's approval. Code creates Typefully **drafts** only. Never send `publish_at`, never call a publish or schedule endpoint, never set `PUBLISH_LIVE` unless he says so in that session.
- No posting, replying, liking or following through browser automation or a headless browser. The Chrome extension in `engagement/` only types a reply; Santosh presses Post.
- His employer, clients and colleagues stay out of all content. Do not write their names anywhere in this repo. They live only in `BRAND_BLOCKED_TERMS` in `.env`.
- No stock, options or trading advice in content. No religion or politics.
- No number or fact without a source link. Mark what is verified, inferred or not confirmed.
- Voice: calm, direct, experienced, plain words, short sentences. No hype words.
- Do not change the video pipeline (scout to reviewer) unless asked. New work goes in new files.
- Run `python -m unittest discover -s tests` before every commit. Work on a branch and open a pull request.

## Daily commands
| Job | Command |
|---|---|
| Topic brief for today | `make brief` |
| One topic to post + thread + carousel | `make social TOPIC="..."` (add `ARGS=--typefully` for one draft) |
| Check a hand-written week | `make social-check WEEK=week-01` |
| Send a week to Typefully as drafts | `make social-drafts WEEK=week-01` |
| What is waiting or published | `make social-list STATUS=scheduled` |
| Tests | `python -m unittest discover -s tests` |

## Where things are
- `content/<week>/posts.yaml`: hand-written posts and carousel files.
- `pipeline/typefully.py`: the only Typefully client (API v2) and the pre-send checks.
- `pipeline/social.py`, `pipeline/carousel.py`: one topic to LinkedIn post, X thread and carousel.
- `pipeline/brief.py`: daily topic brief.
- `engagement/`: reply extension for Chrome. Separate from the Python pipeline.
- `output/`, `state/`, `.env`: local only, not in git.
