# Posting schedule and why (researched 11 Dec 2026)

Times are Riyadh time. They are a starting point: after 3 to 4 weeks, your own numbers decide.
The schedule itself lives in `config/schedule.yaml`.

## The week

| | LinkedIn | X | You |
|---|---|---|---|
| Mon | 16:00 text | 10:00 short post, 17:00 thread | Replies 10:00 and 18:00 |
| Tue | 16:00 text | 10:00 short post, 17:00 thread | Replies 10:00 and 18:00 |
| Wed | 16:00 carousel (PDF) | 10:00 short post, 17:00 thread with the carousel images | Replies 10:00 and 18:00 |
| Thu | 16:00 text | 10:00 short post, 17:00 thread | Replies 10:00 and 18:00 |
| Fri | none | 10:00 short post, 17:00 thread | Replies if free |
| Sat | none | none | Weekly review: read, approve, schedule (30 to 45 min) |
| Sun | none | 10:00 short post, 17:00 thread | Replies 10:00 and 18:00 |

The weekly planner writes one topic per day. Each topic gives a LinkedIn post (Mon to Thu), an X
thread at 17:00 and a short standalone X post at 10:00, all from one model call. Hot news you add
yourself can take any slot: give the item an `at:` time in `posts.yaml`.
Switch the short posts off by removing the `x_single` line in `config/schedule.yaml`.

## What the studies say

| Question | Finding | Source | Status |
|---|---|---|---|
| LinkedIn time | Weekday afternoons. 3 pm to 8 pm, Wednesday 4 pm strongest | Buffer, 4.8M posts, Jul 2026: https://buffer.com/resources/best-time-to-post-on-linkedin/ | Verified |
| LinkedIn time | Weekday 2 to 5 pm in the audience's local time | Iconosquare, 98,554 posts: https://www.iconosquare.com/blog/best-time-to-post-on-linkedin | Verified |
| LinkedIn days | Tue 11 am to 5 pm, Wed 11 am to 4 pm, Thu 1 to 5 pm. Weekends worst | Sprout Social, Mar 2026: https://sproutsocial.com/insights/best-times-to-post-on-linkedin/ | Verified |
| LinkedIn frequency | 2 to 5 posts a week is the first big step up from 1 a week | Buffer, 2M+ posts: https://buffer.com/resources/how-often-to-post-on-linkedin/ | Verified |
| LinkedIn frequency | Personal profiles: best engagement rate at 3 to 4 posts a week | Ordinal: https://www.tryordinal.com/blog/linkedin-content-strategy | Verified, single source |
| LinkedIn format | Document and carousel posts get more reach than the average post | AuthoredUp study as reported by: https://contentin.io/blog/linkedin-content-statistics/ | Secondary source |
| X time | 9 to 11 am on weekdays, Tuesday 9 am best. Evenings worst | Buffer, 8.7M posts, Mar 2026: https://buffer.com/resources/best-time-to-post-on-twitter-x-x/ | Verified |
| X time | Tue to Thu, 12 to 6 pm. Saturday worst | Sprout Social, Mar 2026: https://sproutsocial.com/insights/best-times-to-post-on-twitter/ | Verified |
| Video length on LinkedIn | Engagement and views peak at 120 to 180 seconds | Socialinsider, as reported by: https://socialinsider.io/blog/linkedin-best-practices/amp | Secondary source |
| Video length on LinkedIn | 30 to 60 seconds does best | OpusClip, as reported by: https://www.movavi.io/?p=15766 | Secondary source. Conflicts with the row above |

## How the times were chosen (my reasoning, not from a study)

- All studies give times in the audience's local time. Your audience is spread over the Gulf,
  India, Europe and the US. 16:00 Riyadh is 13:00 in London, 18:30 in India and 08:00 in New York,
  so one LinkedIn slot is inside or near the good window for most of them.
- The two X studies disagree (morning against afternoon). Two slots a day cover both. 17:00 Riyadh
  is 09:00 in New York, the best X hour in the Buffer study for a US audience.
- LinkedIn gets 4 posts a week, never 2 on one day, which sits inside the 2 to 5 range.
- Reply sessions at 10:00 and 18:00: the 18:00 one comes after your own posts go out (answer
  comments first), and it is the US morning, when the AI labs start posting.
- Video times are left open until phase 3. The two length studies disagree, so test both.

## Phases

1. Now: text posts on LinkedIn and X, scheduled weekly.
2. Next: one LinkedIn carousel (PDF) a week in the Wednesday slot, same images on X.
3. Then: 1 to 2 minute videos. Claude writes the script, you record the voice, the engine builds
   the visuals in code. Start with one a week.
