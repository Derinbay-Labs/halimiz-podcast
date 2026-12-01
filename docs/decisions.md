# Standing product decisions

CEO decisions made in the claude.ai Desktop project "Bültenler" (Nov 2026). They were moved here
when management moved to Claude Code on 2026-11-21. Treat them as settled; a change needs a CEO
decision issue.

## Product

- Name "HAL'imiz Ne Olacak?". The publisher field is plain "Derinbay Labs". Site:
  https://halimiz.derinbay.com.
- Source: the daily "AI & Teknoloji Bülteni" (Claude Docs, one doc per month, e.g.
  "AI & Teknoloji Bülteni - 2026.11"). It becomes a NotebookLM audio overview.
- One episode a day, published at 07:00 Istanbul. Past bulletins are not back-filled as episodes
  (a missed day of the running show is caught up).
- AI disclosure wording: "yapay zekâ yardımı ile hazırlanır/hazırlanmıştır". Never use
  "yapay zekâ ile üretilir".
- Fully autonomous: no human review before publishing, and social posts go out without CEO
  approval. Never add an approval gate.

## Hosting and measurement

- Free and self-hosted: audio on GitHub Releases, the RSS feed and site on GitHub Pages
  (`tools/publish.py`, `.github/workflows/publish.yml`). No paid podcast host. DNS for
  derinbay.com is on Cloudflare.
- Downloads go through the OP3 prefix (podcast guid `ed974b2e-9ded-53a9-b6ef-8a43cbb481e2`).
  The site uses Cloudflare Web Analytics.
- The metrics panel is https://panel.derinbay.com, a Cloudflare Worker (`halimiz-panel`). Its data
  comes from `panel/data/metrics.json`, written by the metrics routine.
- Search: the site is in Google Search Console and Bing Webmaster Tools, with the sitemap
  submitted to both.
- Directories: Podcast Index feed 8098838. Spotify and Apple Podcasts are listed.
- YouTube: @halimizpodcast has imported the RSS feed since 11 Nov, starting with 8 Nov. Episodes
  3–7 Nov were uploaded by hand as plain videos. The YouTube check routine publishes any episode
  the import misses.

## Channels and distribution

- Use only podcast-only channels: handle `halimizpodcast`, address podcast@derinbay.com, and
  linkedin.com/company/halimizpodcast. Never use the CEO's personal accounts. The CEO opens new
  accounts; agents fill in the profiles.
- Instagram: Meta closed @halimizpodcast on 2026-11-20, most likely for browser automation
  posting Reels from a brand-new account, and reinstated it in late November. Its stand-in
  @halimiz.podcast (opened 2026-11-21) was permanently closed on 2026-12-01 with no appeal.
  The channel is @halimizpodcast again (CEO, 2026-12-01, #62). No browser Reels or likes on it:
  Instagram posts only through the API (#51 step 2), first API Reel on or after 2026-12-05,
  at most one a day. Posts end in "profildeki link".
- Distribution (CEO, 2026-12-01, issue #46, `docs/adr/0001-api-distribution.md`): YouTube
  Shorts (step 1 of the cutover, issue #51; switches on when the YouTube secrets exist, #52), Instagram Reels and the LinkedIn page post move from Chrome to the official APIs
  (YouTube Data API v3, Instagram API with Unified login and a never-expiring system-user token, amended 2026-12-01, LinkedIn Community Management /
  Posts API); X stays in the browser. `içerik` commits the texts to
  `episodes/<date>/social.json`; `.github/workflows/distribute.yml` posts them on a push or
  dispatch trigger (never `schedule`), only for today's Istanbul date, only after the audiogram
  is re-rendered from `clip.json`, and records post IDs in `episodes/<date>/posts.json` so a
  channel posts once. Cutover is one channel at a time (YouTube, Instagram, LinkedIn); the PR
  that enables a channel's API removes its browser step. Until a channel's cutover PR merges,
  that channel keeps its browser flow (Instagram excepted: no browser flow since #62). Tokens are created once by an OAuth flow piped into
  `gh secret set` and are never printed.
- Instagram engagement (CEO, 2026-11-21): the CEO follows accounts by hand from the phone,
  3-5 a day up to the 25 in `docs/instagram-follow.md`, more only after 2026-12-05 with no
  warnings. Automation never likes, follows, comments or sends messages (browser likes ended
  2026-12-01, #62).
- Browser: the metrics routine, the X posts and, until their API cutover, the LinkedIn post of the morning distribution and the noon distribution use the dedicated kobe Chrome profile `HALimiz` (deviceId
  `f17c296d-28c4-4570-a73d-01a63b5da930`), which holds only the podcast accounts. The YouTube
  subscriber count comes from the YouTube Data API (GCP project `halimiz-podcast-derinbay`, secret `YOUTUBE_API_KEY`).
- Link order in posts:
  - LinkedIn: the episode link first, then "Spotify'da takip et". Through the API the post is an
    article post whose card is the episode page with `quote.png` as its image.
  - X: the episode link last, after Spotify.
  - Shorts: both links.
- Email newsletter: Buttondown, list `halimiz`. The publish workflow sends each episode. The repo
  secret is `BUTTONDOWN_API_KEY`.
  - Sender name: "HAL'imiz Ne Olacak? Günlük AI Bülteni", set as Author name on Buttondown's
    Email settings tab (the e-mail "From" name; the API calls do not set it).
- Postiz was rejected because its stack is heavy and it needs a Meta review. Third-party
  schedulers stay out; the official APIs are called directly (ADR 0001).
- Instagram feed scrolling and likes have no API (CEO, 2026-12-01, #50): they are dropped when
  Reels move to the API; engagement is left to the CEO's manual follows.
- Site content: a glossary under `/sozluk/`, weekly and monthly archive pages, and per-topic
  "Son durum" paragraphs, refreshed weekly by `agents/haftalik-icerik.md`.

## Marketing

- Budget: 10,000 TL. Agents run the ads autonomously and the panel tracks them. The plan is the
  Claude Docs doc "HAL'imiz Ne Olacak? — Pazarlama ve Reklam Planı".
- 90-day target: 500 regular listeners and 300 downloads per day.
- Language: Turkish only for now.
  - Proposed, not decided: a one-week English pilot in early December on a separate feed
    (`/en/feed.xml`), without ads.
  - Proposed, not decided: targeting Turkish speakers in DE, NL and AT with ads.
