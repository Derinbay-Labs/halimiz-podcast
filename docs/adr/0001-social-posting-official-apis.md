---
status: accepted
date: 2026-12-01
deciders: architect (design), CEO (channel move, issue #46, 2026-12-01)
consulted:
informed: team lead, CEO
supersedes:
superseded-by:
---

# 0001 — Post Shorts, Reels and the LinkedIn page post through official APIs

## Context and problem statement

`dagitim-oglen` (12:37: Shorts, Reels) and `dagitim-sabah` (08:41: LinkedIn, X) post by driving
Chrome on kobe from texts içerik (07:36) writes to a Claude Docs queue. That cost one Instagram
account (Meta, 2026-11-20) and cannot be tested. Issue #46 (CEO, 2026-12-01) moves Shorts, Reels
and LinkedIn to official APIs; X stays in the browser. The design is accepted; a channel is enabled
only when its checklist is done. The repo is public, runners are self-hosted and GitHub `schedule`
fires 5–13 h late here (AGENTS.md).

## Decision drivers

- Never post a back-dated episode, never post twice, never post from a personal account.
- Instagram pacing stays: at most one Reel per Istanbul day (CEO, 2026-11-21).
- No new paid service or machine (constitution §2, §11); one channel at a time.
- Public repo: no secret reaches fork code, logs or a non-master ref.

## Considered options (trigger)

1. **Push-triggered** on `episodes/*/social.json` (or `workflow_run` after `transcribe.yml`):
   posts ~07:45–08:15, loses the 08:41/12:37 slots and races the clip re-render.
2. **kobe scheduled task → `workflow_dispatch`** at 08:41 and 12:37: the `panel-metrics.yml`
   pattern already in production.
3. **GCP Cloud Scheduler → GitHub dispatch API**: kobe-free, but needs billing on
   `halimiz-podcast-derinbay` (CEO spend) and a PAT stored in GCP.

## Decision outcome

Chosen: **option 2**. Publish (06:52) and NotebookLM are already kobe-bound, so with kobe down
there is no episode to post: no new failure mode, no cost, current slots kept. Option 1 is rejected
for the slot loss and the race, option 3 for spend.

### 1. Platform access (official docs read 2026-12-01)

**YouTube Shorts — Data API v3.**
- The private lock for unverified/unaudited projects was **reversed on 2026-11-02**: uploads "aren't
  restricted to private viewing mode" and "you don't need an audit to upload public or unlisted
  videos within your default quota" ([revision history][yt-rev], [videos.insert][yt-ins],
  [audits][yt-audit]). Issue #46's audit premise no longer holds; there is no lead time.
- `videos.insert`: 1 unit in its own bucket, 100 calls/day ([videos.insert][yt-ins]). Scopes
  `youtube.upload` + `youtube.readonly` (duplicate check). Set explicitly `privacyStatus=public`,
  `selfDeclaredMadeForKids=false`, `containsSyntheticMedia=true` (today's "altered content: yes")
  and `hasPaidProductPlacement=false`, which no longer defaults (2026-11-16, [revision history][yt-rev]).
- OAuth client in `halimiz-podcast-derinbay`, consent screen External and **In production**: in
  "Testing" refresh tokens expire in 7 days ([OAuth 2.0][g-oauth]). Unverified apps only warn and
  cap at 100 users ([unverified apps][g-unver]): one account needs no Google verification.

**Instagram Reels — Instagram API with Facebook Login for Business** (Business app, Page token).
- Permissions `instagram_basic`, `instagram_content_publish`, `pages_read_engagement`
  ([content publishing][ig-pub]). "If your app only serves your Instagram professional account or
  an account you manage, Standard Access is all your app needs"; App Review is only for Advanced
  Access ([IG with Facebook Login][ig-fbl]); Business apps get Standard Access automatically
  ([access levels][fb-al]). As a precaution the app is set **Live**: Development-mode posts are
  visible to role users only ([app modes][fb-modes]); that page does not cover Business apps.
- Token: a "Facebook User or Page access token"; the IG account must be connected to a Facebook
  Page ([IG with Facebook Login][ig-fbl]). Long-lived Page tokens "do not have an expiration date"
  but can be invalidated ([long-lived tokens][fb-ll]). System-user tokens are not used; their
  lifetime is not stated on [system users][fb-su]. These permissions publish only to the connected
  IG professional account, never to a personal profile.
- Video: **resumable upload** from the runner (`upload_type=resumable`, `rupload.facebook.com`),
  "Only for apps that have implemented Facebook Login for Business" ([content publishing][ig-pub]).
  This avoids `video_url`, which Meta cURLs from a public server; the docs do not say whether
  redirects are followed, and GitHub release downloads redirect.
- 100 API posts per 24 h (`content_publishing_limit`, [content publishing][ig-pub]).
  `media_type=REELS`, `share_to_feed=true`, `is_ai_generated=true` (today's AI label); caption
  ≤ 2,200 chars / 30 hashtags ([media reference][ig-media]). `cover_url` (quote.png) is fetched by
  URL too: unverified, so it is probed with the unpublished-container test; fallback `thumb_offset`.
  (*Unpublished-container test:* create a container from the URL, poll `status_code`, never publish.)
- *Fallback* without a Facebook Page: Business Login for Instagram (`instagram_business_content_publish`,
  Standard Access); its 60-day token needs `refresh_access_token` ([business login][ig-login]) and
  a PAT to write it back; `video_url` is proven with the same test first.

**LinkedIn page post — Community Management API (Posts API).**
- A **vetted** product: Development tier, then Standard tier with a screencast ([overview][li-cm]).
  Vetting needs a registered legal organisation with a commercial use case, a verified business
  email, legal name, address, website, privacy policy and a Page super admin verifying the app; a
  rejected app cannot re-apply ([app review][li-rev]). Development-tier limits (500 requests per app,
  100 per member, [overview][li-cm]) cover one post a day; the docs neither allow nor forbid one
  own Page running on Development tier. No fetched page states a review time.
- Scopes: **only** `w_organization_social` + `r_organization_social`; the consenting member must
  be ADMINISTRATOR, CONTENT_ADMIN or DIRECT_SPONSORED_CONTENT_POSTER ([Posts API][li-posts]).
  `w_member_social` is never requested and `author` is fixed to `urn:li:organization:145420215`,
  so no personal profile can be posted to.
- An image post as today: quote.png via the [Images API][li-img]; the Videos API is not used.
  Commentary is [little text][li-little]: reserved characters (`|{}@[]()<>#\*_~`) are
  backslash-escaped. The API does not scrape URLs into cards ([Posts API][li-posts]).
- Tokens: access 60 days; refresh token 365 days with a fixed TTL, for "approved Marketing Developer
  Platform (MDP) partners" ([refresh tokens][li-rt]). If the token response has no `refresh_token`,
  the access token is stored and re-consent is due every 60 days. A `Linkedin-Version` sunsets
  after about a year ([overview][li-cm]): a yearly version bump.

### 2. Post texts in the repo

İçerik writes `episodes/<date>/social.json` in **the same commit as `clip.json`** (when it writes
one), so one push causes one re-render. Schema, validated with tests:

```json
{"schema": 1, "date": "YYYY-MM-DD",
 "linkedin":  {"text": "..."},
 "x":         {"thread": ["1/ ...", "2/ ..."], "evening": "..."},
 "instagram": {"caption": "..."},
 "youtube":   {"title": "...", "description": "..."}}
```

Assets stay in release `<date>` (`audiogram.mp4`, `quote.png`). X texts are included so the X
routine can later read the repo. İçerik **keeps writing the Claude Docs queue** until no browser
routine reads it (X today); dropping that write is a later change.

### 3. Workflow and trigger

`.github/workflows/social-post.yml`: only `on: workflow_dispatch` with input `slot`
(`morning`|`noon`); `runs-on: [self-hosted, Linux, light]`; `environment: social`;
`concurrency: social-post` (no cancel); `permissions: contents: write, issues: write`. It runs
`tools/social_post.py --slot <slot>` (stdlib only). Slots in `social/channels.json`: morning =
LinkedIn, noon = YouTube + Instagram. kobe Windows tasks `HALimiz social morning` (08:41) and
`HALimiz social noon` (12:37) run `gh workflow run social-post.yml -R Derinbay-Labs/halimiz-podcast
-f slot=<slot>`, set to run as soon as possible after a missed start. **Freshness:** the release
assets must exist and, if `episodes/<date>/clip.json` exists, their `updated_at` must be later than
the last commit touching it. A missing `social.json` or a stale asset is re-checked every 60 s for
up to 20 min, then the job fails.

### 4. Idempotency

Record: `episodes/<date>/posted.json`, `{"<channel>": {"id", "url", "posted_at"}}`, committed
after **each** channel (`Paylaşım: <date> <channel>`, pull-rebase-push retry as in
`panel-metrics.yml`); `GITHUB_TOKEN` pushes start no workflow. Per channel: (1) skip if recorded;
(2) else query the platform: LinkedIn org posts (`q=author`) and the channel's YouTube uploads
created today (Istanbul) whose text contains `bolum/<date>/`, any Instagram `REELS` dated today;
(3) if found, record it and skip, so a run that died between post and record never posts twice;
(4) else post, then record. A failing channel does not stop the others; the job ends red.

### 5. Guards in code (unit tests in `tests/test_social_post.py`)

- **Date:** today in `Europe/Istanbul`, computed at job runtime (a queued job may start late);
  `social.json.date` must equal it. No date input, no override.
- **Instagram pacing:** ≤ 1 Reel per Istanbul day counted on the platform (step 4), so a
  browser-posted Reel counts too. Permanent; stricter than the 2026-12-04 rule.
- **Enable switch:** `social/channels.json` `{"<channel>": {"enabled": false}}`; a missing file or
  key means **off**; a disabled channel is skipped with a notice.
- **Dry run:** `--dry-run` checks auth and read endpoints and validates `social.json`; no post.

### 6. Secrets and public-repo exposure

Secrets live in the **`social` environment** (deployment branch: `master` only):
`YOUTUBE_OAUTH_CLIENT_ID`, `YOUTUBE_OAUTH_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`; `META_PAGE_TOKEN`
(fallback `INSTAGRAM_TOKEN`); `LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET`,
`LINKEDIN_REFRESH_TOKEN` (or `LINKEDIN_ACCESS_TOKEN`); ids go in `social/channels.json`. A local
`tools/social_auth.py` stores tokens via `gh secret set --env social` from stdin, never printed.
Minted tokens get `::add-mask::`; response bodies are never logged (logs are public). No
`pull_request(_target)` or `push` trigger: fork code never meets secrets or runner. **Expiry:** each
run checks its channels' auth; a failure, or LinkedIn expiry within 30 days, opens or updates one
`blocked` issue (+ `ceo-action` if re-consent needs the CEO). Rotation = re-consent.

### Consequences and confirmation

- **Good:** testable, idempotent posting without UI automation; the post record is in git.
- **Cost:** three OAuth apps to keep alive (LinkedIn re-consent yearly or every 60 days), a yearly
  `Linkedin-Version` bump, a Facebook Page, kobe's tasks; LinkedIn may stay in the browser.
  X, the Instagram likes and the Docs queue are unchanged for now.
- **Confirmation:** `tests.yml` runs the guard, schema and idempotent-skip tests; review checks
  triggers, environment and masking; each channel's first live post is read back (YouTube
  `privacyStatus == public`, which also re-checks the 2026-11-02 reversal read via a summarising
  fetch; IG `media_product_type == REELS`; LinkedIn author is the org). Stdlib only: no versions.

## Cutover checklist per channel

Order **YouTube → Instagram → LinkedIn** (shortest access path first). First merge the workflow
PR (switches off) and the içerik `social.json` PR (`RemoteTrigger update`); create both kobe
tasks. Per channel one PR flips the switch and removes the browser step; its merge and the Claude
Desktop edit on kobe both fall **between 13:00 and 08:00**, since task and routine fire in the
same minute and neither dedup would see the other.

**YouTube Shorts**
- [ ] Agent: enable YouTube Data API v3 in `halimiz-podcast-derinbay`, create a Desktop OAuth
      client, consent screen External + In production with the two scopes.
- [ ] Agent in kobe's `HALimiz` Chrome profile: consent as the channel's Google account → secrets
      (**ceo-action** only if Google asks for a second factor).
- [ ] `--dry-run`; PR: enable + remove the Shorts step from `dagitim-oglen.md`; verify `public`.

**Instagram Reels**
- [ ] **ceo-action:** choose the Facebook identity, create a Facebook Page, connect
      @halimiz.podcast and be developer admin of a Business app (CEO's account, 2FA), or the fallback.
- [ ] Agent in the CEO's signed-in browser: Facebook Login for Business, the three permissions,
      app Live, long-lived Page token → secret; `content_publishing_limit` and the cover probe pass.
- [ ] `--dry-run`; PR: enable + remove the Reels step (likes step stays, see below); verify.

**LinkedIn page post**
- [ ] **ceo-action:** create the developer app on the page, submit the Development-tier form
      (legal organisation, business email verification), verify the app as page super admin.
      If rejected, LinkedIn stays in the browser; record it on #46.
- [ ] Agent in the CEO's signed-in browser: consent with org scopes only → secrets; note whether a
      refresh token was issued (365-day vs 60-day re-consent).
- [ ] `--dry-run`; PR: enable + remove the LinkedIn step from `dagitim-sabah.md` (X stays); verify.

**Open items for the lead (not decided here):** `agents/olcum.md` takes distribution health from
the Docs Arşiv and must read `posted.json` for API channels; after the Shorts and Reels cutover
the noon routine only likes Instagram posts, so keeping it is a product call.

## More information

[yt-rev]: https://developers.google.com/youtube/v3/revision_history
[yt-ins]: https://developers.google.com/youtube/v3/docs/videos/insert
[yt-audit]: https://developers.google.com/youtube/data/guides/quota_and_compliance_audits
[g-oauth]: https://developers.google.com/identity/protocols/oauth2
[g-unver]: https://support.google.com/cloud/answer/7454865
[ig-pub]: https://developers.facebook.com/docs/instagram-platform/content-publishing/
[ig-fbl]: https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/overview
[ig-media]: https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media
[ig-login]: https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/business-login
[fb-al]: https://developers.facebook.com/docs/graph-api/overview/access-levels/
[fb-ll]: https://developers.facebook.com/docs/facebook-login/guides/access-tokens/get-long-lived
[fb-modes]: https://developers.facebook.com/docs/development/build-and-test/app-modes
[fb-su]: https://developers.facebook.com/docs/marketing-api/system-users/overview
[li-cm]: https://learn.microsoft.com/en-us/linkedin/marketing/community-management/community-management-overview
[li-rev]: https://learn.microsoft.com/en-us/linkedin/marketing/community-management-app-review
[li-posts]: https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api
[li-img]: https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/images-api
[li-little]: https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/little-text-format
[li-rt]: https://learn.microsoft.com/en-us/linkedin/shared/authentication/programmatic-refresh-tokens
