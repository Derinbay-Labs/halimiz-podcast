---
status: accepted
date: 2026-12-01
deciders: architect
consulted: team lead
informed: team lead, CEO
supersedes:
superseded-by:
---

> **Superseded in part 2026-12-02 (#84).** Instagram is removed from the pipeline (CEO): every
> Instagram part of this ADR, including the amendment below, is history only.

> **Amendment 2026-12-01 (#51 step 2).** New Meta apps cannot use Instagram API with Instagram
> Login. Instagram uses Unified login on `graph.facebook.com` (pinned `v25.0`) with a
> never-expiring system-user token: the 60-day token, its refresh, `SECRETS_WRITER_TOKEN` and an
> Instagram mode in `oauth_bootstrap.py` are dropped. `is_ai_generated` is not sent.

# 0001 — Post Shorts, Reels and the LinkedIn page post through the official APIs

## Context and problem statement

Today three kobe-bound Claude routines post the daily social content by driving the `HALimiz`
Chrome profile: `agents/dagitim-oglen.md` uploads the YouTube Short and the Instagram Reel at
12:37, `agents/dagitim-sabah.md` posts the LinkedIn page post (with `quote.png`) and the X
thread at 08:41. The texts are written by `agents/icerik.md` (steps 3–5) into a Claude Docs
queue that only routines can read. Browser posting is slow, breaks on UI changes, needs kobe
awake with Claude Desktop running, and most likely got the first Instagram account
(@halimizpodcast) permanently closed on 2026-11-20. The CEO decided on 2026-12-01 (issue #46)
that YouTube Shorts, Instagram Reels and the LinkedIn page post move to the official APIs; X
stays in the browser. This ADR fixes the design, the credential model and the cutover order.
It reverses the "agents post through Chrome" and "Postiz rejected" lines of
`docs/decisions.md` for these three channels only.

## Decision drivers

- No GitHub `schedule` trigger: this repo's crons fire 5–13 h late. Push, `workflow_dispatch`
  and kobe's Windows Task Scheduler dispatch (the `HALimiz panel-metrics` pattern) are allowed.
- Idempotent: a channel posts at most once per episode; post IDs live in the repo.
- Never post for a back-dated episode (publish catches up three days).
- Post only after the audiogram and quote card were re-rendered from today's `clip.json`.
- Credentials are created once, piped straight into `gh secret set`, never printed.
- One-owner company: no new paid service, no server to run, no App Review where avoidable.
- Instagram pacing (at most one Reel a day until 2026-12-04) and the AI disclosure stay; the
  per-channel idempotency keeps Instagram at one Reel a day.

## Considered options

1. **GitHub Actions workflow calling each official API** (push/dispatch-triggered, texts in
   the repo, IDs recorded in the repo).
2. **A kobe-local script run by Windows Task Scheduler**, reading tokens from kobe.
3. **A third-party scheduler (Postiz, Buffer and similar).**
4. **Keep Chrome automation** (do nothing).

## Decision outcome

Chosen: **option 1, a GitHub Actions workflow per the design below**, because it removes the
kobe/Desktop dependency for three channels, reuses the existing release/transcribe pipeline
and secret store, and needs no new service or spend.

### Design

**Texts in the repo.** `içerik` stops writing the Shorts, Reels and LinkedIn items to the
Claude Docs queue and commits `episodes/<date>/social.json` instead, in the same commit as
`clip.json` when it writes one (X items stay in the queue while X is browser-posted):

```json
{
  "date": "2026-12-02",
  "youtube":   {"title": "...", "description": "..."},
  "instagram": {"caption": "..."},
  "linkedin":  {"text": "...", "title": "...", "description": "..."}
}
```

**Posting workflow.** New `.github/workflows/distribute.yml` running `tools/distribute.py`
(Python standard library, like `tools/youtube_followers.py`) on `ubuntu-latest`, with
`concurrency: distribute` (no cancel). Triggers:

- `push` to `master` on `episodes/*/social.json` (içerik's commit);
- `workflow_dispatch`, fired by the last step of `transcribe.yml` after it uploads re-rendered
  assets (same `gh workflow run` it already uses for `pages.yml`; a `GITHUB_TOKEN` push would
  not trigger workflows, a dispatch does);
- `workflow_dispatch` from a kobe Task Scheduler entry `HALimiz distribute` at 12:45 Istanbul
  as a backstop retry. It is harmless because the run is idempotent.

Each run takes **today's Istanbul date only** (UTC+3, no DST, as in `youtube_followers.py`) and
never accepts a date input. It exits 0 without posting when:

1. `episodes/<today>/social.json` is missing (back-dated or catch-up episodes are never
   posted, because their date is not today);
2. the release `<today>` lacks `audiogram.mp4` or `quote.png`;
3. `episodes/<today>/clip.json` exists and the release assets' `updated_at` is older than the
   committer time of the last commit touching that `clip.json` (the re-render has not landed;
   the dispatch from `transcribe.yml` re-runs the check when it has).

Then, per enabled channel, in the order YouTube, Instagram, LinkedIn: skip if
`episodes/<today>/posts.json` already holds an ID for it; otherwise check the platform's latest
items for today's post (title/caption match, the same guard the browser routines use, to cover
a crash between posting and committing), post, and immediately commit and push the ID
(`git pull --rebase` then push, as `transcribe.yml` does). A failing channel fails the job
after the others have run; the 12:45 backstop retries it. The enabled-channel list is one
constant in the workflow, so enabling a channel is a one-line change.

```json
{"youtube": {"id": "...", "url": "https://youtube.com/shorts/...", "at": "2026-12-02T08:05:11+03:00"}}
```

**Per-channel calls (verified 2026-12-01, sources below).**

| Channel | API and calls | Settings carried over from the browser flow |
|---|---|---|
| YouTube Short | Data API v3 `videos.insert`, resumable upload of the downloaded `audiogram.mp4`, scope `youtube.upload` | `status.privacyStatus=public`, `status.selfDeclaredMadeForKids=false`, `status.containsSyntheticMedia=true`, title/description from `social.json`. Vertical 60 s video is classified as a Short by YouTube. |
| Instagram Reel | Instagram API with Unified login (`graph.facebook.com/v25.0`): `POST /<IG_ID>/media` with `media_type=REELS`, `video_url`, `cover_url`; poll `status_code` once a minute up to 5 min; `POST /<IG_ID>/media_publish`; fetch the `permalink` | caption from `social.json`, `cover_url` = `quote.png`, `share_to_feed=true`; no `is_ai_generated` (Meta documents it only for the other login types) |
| LinkedIn page post | Images API `initializeUpload` (owner `urn:li:organization:145420215`), PUT `quote.png`, then Posts API `POST /rest/posts` as the organisation with `content.article` (`source` = episode page, `thumbnail` = the image URN) | Text from `social.json`. The API does not scrape link previews, so the article card is set explicitly: the episode page becomes the card, with `quote.png` as its image, which the browser flow could not do (it had to drop the card to attach the image). |

**Instagram media URL.** Meta fetches `video_url`/`cover_url` itself; the docs require a public
server and do not mention redirects. A GitHub release URL answers `302` to a signed
`release-assets.githubusercontent.com` URL that expires in about an hour and is served as
`application/octet-stream` (checked with `curl -I` on 2026-12-01). Resumable upload from the
runner is documented only for Facebook Login for Business. So `distribute.py` resolves the
redirect and passes the signed URL just before creating the container, and the cutover probes
it with an unpublished container (below). Fallback if Meta rejects it (error subcode 2207052):
switch the Instagram path to resumable upload with `rupload.facebook.com`, which
needs a Facebook Page linked to @halimizpodcast; that is a new decision, not part of this ADR.

**Credentials.** Created once per channel by a local bootstrap script (`tools/oauth_bootstrap.py`,
built in the implementation issue) that opens the consent page, receives the code on a
localhost redirect, exchanges it, and pipes the long-lived token into
`gh secret set <NAME> --repo Derinbay-Labs/halimiz-podcast` on stdin; nothing is printed or
written to disk. In the workflow every token is passed through `::add-mask::`.

| Secret | Lifetime and refresh |
|---|---|
| `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN` | Refresh token does not expire while the consent screen is **In production**; it dies after 7 days if left in **Testing**, after 6 months unused, or on revocation. Each run mints a 1 h access token. |
| `INSTAGRAM_TOKEN` (repo variable `INSTAGRAM_USER_ID`) | System-user access token of the Meta app "HAL'imiz Publisher" (business portfolio "Derinbay Labs"); it never expires. No refresh, no rotation, no secrets-writing PAT. Generated once in the Meta dashboard and piped into `gh secret set INSTAGRAM_TOKEN`. |
| `LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET`, `LINKEDIN_REFRESH_TOKEN` (the page URN is a constant in `distribute.py`; scopes `w_organization_social r_organization_social`; consent redirect `http://localhost:8766/callback`; 8765 is the newtab helper's port) | Access token 60 days, refresh token 365 days from consent and **not** extended by refreshing. Each run mints an access token; re-consent once a year (calendar it as a `ceo-action` issue 30 days before expiry). |

### Cutover plan

One channel at a time, shortest lead time first. The PR that enables a channel's API also
removes that channel's browser step from `agents/*.md` and its queue item from
`agents/icerik.md`; the live kobe routine is edited in Claude Desktop right after merge, before
its next run, and checked with `tools/check_routines.py`. If the live edit slips a day, the
browser routine's "already posted today" check prevents a double post.

| # | Channel | Feasible | Lead time | Steps | CEO actions (`ceo-action` issues) |
|---|---|---|---|---|---|
| 0 | all | — | 1 day | Implementation issue (normal route): `social.json` in `icerik.md`, `distribute.py`, `distribute.yml` with no channel enabled, `transcribe.yml` dispatch step, kobe `HALimiz distribute` task, `oauth_bootstrap.py`, tests. Dry-run mode logs what it would post. | none |
| 1 | YouTube Shorts | Yes, public uploads without audit | same day | In GCP project `halimiz-podcast-derinbay`: OAuth client (Desktop app), consent screen External and **In production** (unverified is fine for one user). Bootstrap the refresh token. Enable `youtube`; remove step 2 of `dagitim-oglen.md`. Verify the first Short is public, not made for kids, with the altered-content label. | Sign in as the channel owner (podcast Google account / brand channel) and approve the consent, clicking through "Google hasn't verified this app". |
| 2 | Instagram Reels | Yes, Standard Access, no App Review | Done: probe FINISHED and channel enabled 2026-12-01 (CEO) | Meta app "HAL'imiz Publisher" (ID 1744032047079795, API setup with Unified login, configuration id 1872674010551297, business portfolio "Derinbay Labs"); a system-user token, no OAuth bootstrap. Probe: run `distribute.yml` with the `probe` input (creates a container with the resolved release URL, checks it reaches `FINISHED`, **never publishes**; an unpublished container expires on its own). Enable `instagram`; the browser Reels step of `dagitim-oglen.md` is already off since #62; retire that routine. | (a) Generate the system-user token once in the Meta dashboard and pipe it into `gh secret set INSTAGRAM_TOKEN`; (b) set the repo variable `INSTAGRAM_USER_ID`; (c) pass any second factor. |
| 3 | LinkedIn page post | Yes, needs Community Management API approval | no published review time, plan for several weeks; apply on day 0 | New LinkedIn developer app associated with the HAL'imiz page, request **Community Management API** (Development tier: 500 calls/app/day, enough for one post; must reach Standard tier within 12 months by screencast review). Bootstrap the refresh token. Enable `linkedin`; remove step 2 of `dagitim-sabah.md` (X stays). | (a) Supply the legal organisation name, registered address and privacy-policy URL (access is limited to registered legal organisations; halimiz.derinbay.com has no privacy page yet); (b) verify the app as the page's super admin; (c) approve the consent as page admin; (d) verify podcast@derinbay.com if it is the form's business email. |

**Decided (CEO, 2026-12-01, #50): Instagram scrolling and likes are dropped.** No API covers
feed scrolling or liking others' posts. Options: (a) keep a browser-only noon routine that
scrolls and likes up to 3 posts; (b) drop them and leave engagement to the CEO's manual phone
follows. Chosen: **(b) drop**, because the likes are the only remaining browser
automation on an account whose predecessor was closed for automation, and three likes a day
add little reach. With (b), `dagitim-oglen` is retired once step 2 lands.

### Consequences

**Good**
- Shorts, Reels and the LinkedIn post no longer depend on kobe being awake or on Claude Desktop;
  only the X thread does.
- Posts happen minutes after the content commit instead of at fixed browser slots, with IDs and
  URLs in git, so the metrics routine and the site can link them.
- The AI disclosure and made-for-kids flags are set as API fields instead of by clicking.
- Instagram posting goes through Meta's sanctioned path, removing the main ban risk.

**Bad / cost**
- Two OAuth apps to keep alive: yearly LinkedIn re-consent, a Google refresh token that a revocation or 6 months idle kills.
- LinkedIn pins a `Linkedin-Version` (YYYYMM) that LinkedIn sunsets after about a year;
  Renovate does not bump it, so it is a yearly manual change.
- LinkedIn Development tier is meant for building; Standard tier needs a screencast review
  within 12 months, and a rejection means a new app.
- Instagram depends on Meta fetching a redirecting GitHub asset URL until the probe proves it.
- Posting time moves from 08:41/12:37 to whenever content is ready (about 07:40–08:10).

**Neutral**
- X keeps the Claude Docs queue and the morning browser routine.
- Publish, transcribe and the release layout are unchanged except for one dispatch step.

### Confirmation

- Unit tests for `distribute.py`: date gate (yesterday's `social.json` is ignored), freshness
  gate (stale asset vs newer `clip.json` commit), skip when `posts.json` has the channel, and no
  token in any log line.
- Each cutover PR shows the first live post's URL from `posts.json` in its description.
- `tools/check_routines.py` passes after each live routine edit.
- Review: a PR that enables a channel must remove its browser step in the same diff.

## Pros and cons of the options

### Option 1 — GitHub Actions workflow
- Good, because it runs without kobe, uses the existing secret store and release assets, and
  the run log is the audit trail.
- Good, because push/dispatch triggers fire on time, unlike `schedule`.

### Option 2 — kobe Task Scheduler script
- Good, because tokens could stay on kobe and no PAT is needed.
- Bad, because it keeps the kobe single point of failure the change is meant to remove, and
  tokens on a desktop disk are harder to keep out of agent reach (§9).

### Option 3 — third-party scheduler
- Good, because the vendor holds the app reviews.
- Bad, because it is a new service and likely spend, Postiz was already rejected for weight and
  Meta review, and credentials leave the company.

### Option 4 — keep Chrome automation
- Good, because it costs nothing now.
- Bad, because it already lost one Instagram account, breaks on UI changes and needs kobe.

## More information

No dependency versions are added (standard library only). Docs checked on 2026-12-01:

- YouTube `videos.insert` (settable `selfDeclaredMadeForKids`, `containsSyntheticMedia`;
  scopes; quota): https://developers.google.com/youtube/v3/docs/videos/insert
- YouTube revision history (2026-11-02: uploads from unverified projects are no longer locked
  to private; 2026-06-01: `videos.insert` has its own quota bucket, default 100 calls/day):
  https://developers.google.com/youtube/v3/revision_history and
  https://developers.google.com/youtube/v3/getting-started
- YouTube audit (needed only for quota above default):
  https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits
- Google refresh-token expiry, 7 days in Testing:
  https://developers.google.com/identity/protocols/oauth2 ; unverified-app exemptions:
  https://support.google.com/cloud/answer/13464323
- Instagram content publishing (Unified login, permissions, 100 API posts per 24 h,
  `is_ai_generated`, resumable upload only with Facebook Login):
  https://developers.facebook.com/docs/instagram-platform/content-publishing/
- Instagram media reference (`video_url` public, `cover_url`, Reels specs):
  https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media
- Instagram App Review table (own business, Standard Access, not required):
  https://developers.facebook.com/docs/instagram-platform/app-review
- Instagram error 2207052 (media could not be fetched):
  https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/error-codes
- LinkedIn access tiers and `w_organization_social`:
  https://learn.microsoft.com/en-us/linkedin/marketing/increasing-access
- LinkedIn Community Management review requirements:
  https://learn.microsoft.com/en-us/linkedin/marketing/community-management-app-review
- LinkedIn refresh tokens (60-day access, 365-day refresh):
  https://learn.microsoft.com/en-us/linkedin/shared/authentication/programmatic-refresh-tokens
- LinkedIn Images and Posts APIs (organisation image upload, article posts need an explicit
  thumbnail): https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/images-api
  and https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api

Issue: Derinbay-Labs/halimiz-podcast#46.
