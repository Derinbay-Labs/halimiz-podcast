# Daily vertical clip (Reels and Shorts): design options

> **Superseded in part 2026-12-02 (#84).** Instagram is removed from the pipeline: the clip is
> posted to YouTube Shorts only. Reels mentions below are design history.

Issue #66. Status: **CEO picked option B · Grafik vuruşlar (2026-12-01)**; A is its fallback
render, C and C+ are not pursued. Mockups: [`mockups/index.html`](mockups/index.html). Open the file in a
browser. The "Güvenli alanları göster" checkbox overlays the platform UI zones.

## 1. User goal

A listener scrolling YouTube Shorts should stop within the first two seconds,
understand the day's headline without sound and follow the account or open the episode. The CEO
asked for a clip that is "görsellerle bezeli, albenisi yüksek" (2026-12-01). One 1080×1920
render of 45–60 s serves both channels (ADR 0001, `docs/decisions.md` › Channels).

## 2. Entry points

- Production: the içerik routine (07:36) picks the clip and writes `episodes/<date>/clip.json`.
  `tools/social.py` renders `audiogram.mp4` in `.github/workflows/transcribe.yml`, and
  `distribute.yml` posts the result to Shorts (08:41).
- Viewer: the Reels or Shorts feed, the profile grid (cover frame) and a shared link. The clip
  leads to `halimiz.derinbay.com` and the follow button.

## 3. Flow (timeline of one clip)

1. **0.0–2.5 s: hook.** Frame 0 is fully composed, with no fade-in from black, because it is
   also the grid thumbnail. It shows the hook headline (A, C) or the hook card (B) together with
   the first caption.
2. **2.5 s to end−3 s: body.** Word-by-word captions run with the audio-reactive visual
   (waveform or HAL ring) and the progress bar. B adds a topic title and beat cards. C adds the
   HAL ring centre value and the "SIRADA" band.
3. **Last 3 s: end card.** The end card shows the wordmark, `halimiz.derinbay.com`, the
   platform names as text only, `Takip et: @halimizpodcast` and the AI disclosure line. B also
   shows a recap of its beats. The audio continues under the end card and fades out over the
   last 0.5 s.
4. Both platforms loop the clip. The cut from the end card back to frame 0 stays clean because
   frame 0 is static for its first 0.3 s.

## 4. Options

All three options keep today's tokens and stay inside the safe area. All three can be built
with no spend. C+ is an optional add-on that needs spend.

| Option | Mockup | Strengths | Weaknesses |
|---|---|---|---|
| **A · Kinetik altyazı.** A hook headline (0–2.5 s), then a sticky topic line, word-by-word karaoke captions (the current word on an amber pill; keywords amber **and** underlined; upcoming words muted), a waveform that moves with the audio, a progress bar and an end card. | `mockups/index.html` row A | Smallest change: ffmpeg `subtitles` (libass ASS karaoke `\k` tags) plus `showwaves`, all already in CI. Fastest render. Most robust: no new routine fields apart from `hook`. | Least "decorated". Every day looks the same apart from the words. The visual interest comes from type alone. |
| **B · Grafik vuruşlar.** Everything in A, plus motion-graphic cards driven by a `beats` list in `clip.json`: a big number or key term with an in-house icon, a topic title card and a three-beat recap on the end card. The hook is the first beat card. Missing or invalid beats fall back to A. | row B | Delivers the "visuals" ask with information, not decoration: the viewer gets the numbers with the sound off. Varies every day. Uses only our own type and icons, so carries no copyright risk. Degrades safely to A. | The içerik routine must write `hook`, `topic` and 2–4 beats well every day. Adds an icon set (12 glyphs) and card animation code. |
| **C · HAL Stüdyo.** A brand character: a radial "HAL ring" of 72 bars (the cover waveform bent into a circle) pulses with the audio as the on-screen host. Its centre shows the key number or the HAL monogram. A "GÜNLÜK YAPAY ZEKÂ GÜNDEMİ" label sits on top and an amber "SIRADA" band shows the episode's other stories. Captions are as in A. | row C | Strongest, most recognisable brand asset. It can carry over to YouTube thumbnails and the site. It works without beats: the centre falls back to the HAL monogram. | Less information per frame than B. The ring needs per-frame drawing (Pillow → ffmpeg pipe), which is slower. The character risk: it must stay amber and bar-shaped, never a red lens (HAL 9000 association). |
| **C+ · YZ illüstrasyon eklentisi** (on B or C). **HARCAMA ONAYI GEREKİR.** One abstract AI-generated illustration per beat, with a slow Ken Burns move behind the card. Each image carries a "YZ ile üretilmiş görsel" label. | row C+ (placeholder art only) | Most visually rich. Different every day. | Paid image API. Unit price **unverified**: the CEO must approve the spend and the architect must name the vendor and its price. Adds an external dependency and a failure mode. Weaker style consistency. The platforms' AI-content labelling applies. |

**Recommended default: B (Grafik vuruşlar).** B adds real visual richness at zero spend and
uses only our own type and icons. It turns the episode's numbers into the sound-off hook that
Reels and Shorts reward. Building A first as B's base de-risks it, and the automatic fallback to
A keeps a bad beats day harmless.

### What the içerik routine must produce

All options need a caption correction source (see "Caption text" below).

| Field in `clip.json` | A | B | C |
|---|---|---|---|
| `start`, `duration` (45–60), `quote` | as today | as today | as today |
| `hook`: ≤ 32 characters, the headline shown 0–2.5 s | required (fallback: shortened episode title) | optional (the first beat is the hook) | required |
| `topic`: ≤ 28 characters, the sticky topic line | optional (fallback: `hook`) | required | optional |
| `beats` (below) | ignored | 2–4 | 0–3 (centre value only) |
| `next`: ≤ 40 characters, the other stories for the SIRADA band | — | — | optional (fallback: the band is hidden) |

```json
{"start": 94.5, "duration": 60, "quote": "…",
 "hook": "Anthropic frene bastı: 6 hafta",
 "topic": "Anthropic’in eğitim molası",
 "beats": [
   {"at": 107.6, "kind": "number", "value": "6 hafta", "label": "Ön eğitim ertelendi", "icon": "pause"},
   {"at": 136.0, "kind": "number", "value": "14 gün", "label": "Yeni modeller karantinada", "icon": "shield", "tag": "GÜVENLİK"},
   {"at": 145.4, "kind": "number", "value": "60–90 gün", "label": "İstenen yasal hız sınırı", "icon": "scales"}]}
```

Beat rules, which the renderer validates. An invalid beat is dropped and logged. With fewer
than 2 valid beats, B renders as A.

- `at` is the **start of a transcript segment** in episode time, copied verbatim from
  `transcript.json` (ADR 0002). The renderer subtracts `start` and snaps it to the nearest segment start within
  0.5 s, else drops the beat. Beats are ≥ 6 s apart. A card shows for 3.5 s and never after
  `duration − 3`.
- `kind` is `number`, `term` or `chapter`. `value` is ≤ 12 characters, `label` ≤ 44, `tag` ≤ 12.
- `value` and `label` arrive **already formatted in Turkish**: `%40`, `1,5 milyar $`, `60–90 gün`,
  `100+`. The renderer never reformats numbers. A money figure keeps its currency symbol as
  written in the episode. A rise or fall uses the `up` or `down` icon **and** a sign
  (`+%12`, `−%8`), never colour alone.
- `icon` is a key from the in-repo set: `pause`, `shield`, `scales`, `users`, `chip`, `clock`,
  `chart-up`, `chart-down`, `money`, `lock`, `globe`, `rocket`. An unknown key renders the card
  without an icon. The set contains no company logos and no third-party marks.

### Caption text (all options)

Burned-in captions at 64–80 px make transcript errors very visible. In the 2026-12-01 window,
the glossary (`seo.fix_text`) fixes "Antropi'in" but leaves "Antropic", "o deyi" (Amodei) and
"regulasyon". Also, `social.py` does not apply `fix_text` today. Minimum requirement: captions
go through `seo.fix_text`. The option the architect chooses is either glossary growth, or içerik
writing a `captions` override for the clip window (the segment index plus corrected text).
This is an open question for the architect.

### Rendering approach and cost

ADR 0002 settles the renderer: Pillow draws captions and cards, ffmpeg composes; the ASS
karaoke route below is not used because libass cannot draw the per-word pill.

These render times are **estimates** for a 60 s clip at 30 fps on a 4-vCPU `ubuntu-latest`
runner. Today's audiogram takes well under a minute. The budget is içerik's stated 3–4 min
re-render, and the result must land before the 08:41 distribution.

| | A | B | C | C+ |
|---|---|---|---|---|
| Renderer | ffmpeg: `showwaves` and `subtitles` (an ASS file with karaoke tags) + static Pillow PNGs (hook, end card) | A + Pillow-rendered card PNGs; short pop-in sequences (8 frames) placed with `overlay=enable` | Python + Pillow draw each frame (ring from numpy RMS per frame) piped as raw video to ffmpeg; captions via ASS | B or C + an image API call per beat and a cache of the images in the release |
| New dependencies | none | none (numpy optional) | numpy | paid API, secret |
| Render time (estimate) | 30–60 s | 1–2 min | 2–4 min | B or C + 30–90 s of API time |
| Complexity | low | medium | medium–high | high |

**Word timing.** The karaoke captions need word timestamps. `transcribe.py` runs with
`word_timestamps=False`, so `transcript.json` has segments only. The mechanism is the
architect's call: whole-episode word timestamps, or re-aligning only the clip window at render
time. When word timing is missing, the captions degrade to **phrase-chunk highlighting**: the
segment is split into chunks of 2–3 words, each timed in proportion to its character count, and
the current chunk is shown on the pill.

**Remotion** (a React renderer, headless Chromium) can draw any of A–C with smoother motion.
Its LICENSE.md (checked 2026-12-01) grants a free license to "a for-profit organization with up
to 3 employees". Derinbay Labs qualifies while it stays at that size; a company license is
needed beyond it. Remotion would add a Node and Chromium runtime to a Python repository. It is
not the default, and the architect decides whether to use it (§10).

## 5. Screen states (render fallbacks)

There is no interactive loading or offline state: the clip is rendered once in CI.

| Condition | Behaviour |
|---|---|
| No `clip.json` (empty) | start 30 s, duration 60 s (today's default); the hook falls back to the episode title shortened to 32 characters; the clip renders as A. |
| No `transcript.json` (error) | no captions; the hook headline stays on as a large title, with the waveform or ring and the end card. The render must not fail. |
| No word timing (partial) | phrase-chunk highlighting as described above. |
| Missing or invalid `beats` or `next` (partial) | B renders as A; C shows the HAL monogram and hides the band. Every dropped beat is logged with the reason. |
| Rendering in progress or offline | not applicable: CI renders once; `distribute.yml` posts only an existing file. |

## 6. Components and tokens

The clip reuses the existing tokens from `tools/social.py`: background `#0e1117`, ink
`#f3efe6`, muted `#9aa0ad` and accent `#f59e0b`. It also reuses the cover's amber and cyan glow
(`assets/cover.html`) and Inter, falling back to DejaVu. There are two new tokens:
`surface #161b24` (the card background) and `track #262c38` (the progress track). The current
static waveform and subtitle block do not fit, because neither can highlight words or carry
data. New components:

| Component | A | B | C |
|---|---|---|---|
| Hook headline (112 px, 900 weight, max 3 lines) | ✓ | — (beat card) | 62 px topic + ring centre |
| Karaoke caption (64 px, 800 weight, max 2 lines of ≤ 24 characters, centred, top y = 1170) | ✓ | ✓ | ✓ (y = 1100) |
| Progress bar (880×12, y = 1452) | ✓ | ✓ | ✓ (y = 1340) |
| Beat card, topic title card, recap list, icon set | — | ✓ | — |
| HAL ring, SIRADA band | — | — | ✓ |

**Layout grid.** The safe content box is x 60–940, y 220–1540. Nothing other than the
background and glow sits outside it. This includes the brand label, the progress bar and the
disclosure line (today's label at y = 96 and footer at y = 1780 move inside). Uppercase Turkish
needs locale-aware casing: `str.upper()` turns "i" into "I", not "İ". The renderer uses a
Turkish upper-case helper, or the copy is written in upper case.

**Motion.** Card pop-in: scale 0.92 → 1 and opacity 0 → 1 over 8 frames. Card exit: fade over
6 frames. The ring and waveform follow the audio RMS, smoothed over 3 frames. There are no
flashes and no full-screen colour changes.

## 7. Copy

| Key | TR | EN | Notes |
|---|---|---|---|
| brand_label | HAL’imiz Ne Olacak? · 1 Aralık | — | the date in Turkish (`tr_date`) |
| c_label | GÜNLÜK YAPAY ZEKÂ GÜNDEMİ · 1 ARALIK | — | C only; Turkish upper case |
| disclosure | Bölümler yapay zekâ yardımı ile hazırlanır | — | on every frame, 28 px muted, y = 1482 |
| end_lead | Bölümün tamamı | — | |
| end_url | halimiz.derinbay.com | — | |
| end_platforms | Spotify · Apple Podcasts · YouTube | — | text names only, no logos |
| end_follow | Takip et: @halimizpodcast | — | |
| recap_title | Bugün kısaca | — | B end card |
| topic_tag | KONU | — | B chapter card |
| next_tag | SIRADA | — | C band |
| ai_image_label | YZ ile üretilmiş görsel | — | C+ only, on every generated image |

The clip is Turkish only, so there is no EN copy. Numbers follow Turkish formatting, as
written by içerik.

## 8. Accessibility acceptance criteria

- Caption and headline text meet ≥ 4.5:1: ink on background is 16.5:1, amber on background
  8.8:1, background on the amber pill 8.8:1, muted (upcoming words, disclosure) on background
  7.2:1, ink on the card surface 15.0:1 and amber on the card surface 8.0:1. On the progress
  bar, amber against the track is 6.5:1.
- Caption size is ≥ 64 px at 1080 width, captions are ≤ 2 lines, and each caption chunk stays
  on screen ≥ 0.7 s.
- Emphasis never relies on colour alone: the current word sits on a pill shape, keywords are
  underlined as well as amber, and a rise or fall carries a sign and an icon.
- No content flashes more than 3 times per second (WCAG 2.3.1). The audio-reactive motion
  changes bar size, not screen brightness.
- Captions match the audio after correction. Every word in the clip window appears; captions
  are not summarised.
- `social.json` descriptions carry the hook as text, so the content is available without the
  video.
- Touch targets, focus order and screen-reader labels for controls: not applicable, because the
  video has no controls of its own and the platform player provides them.
- Light/dark: not applicable, because there is a single dark render.

## 9. Platform notes

- One file serves both channels. The safe zones are the union of the Reels and Shorts overlays
  (top 220, bottom 380, right 140 px).
- Reels uses frame 0 as the grid cover, which is why frame 0 is fully composed. Shorts may pick
  its own thumbnail.
- Duration 45–60 s fits both channels' limits.

## 10. Open questions

1. ~~Which option~~: B, decided by the CEO on 2026-12-01; C+ not pursued.
2. ~~Word timing and caption correction source~~: sidecar `words.json` from whole-episode
   `word_timestamps`; glossary plus an optional validated `captions` override. See ADR 0002.
3. ~~Pillow and ffmpeg, or Remotion~~: Pillow draws, ffmpeg composes; no Remotion. See ADR 0002.
4. ~~İçerik prompt in the same slice~~: no, it ships last; the renderer degrades to A. Beat `at`
   is episode time (ADR 0002, `clip.json` contract).
5. C+ only: the image vendor, its unit price and the monthly cap. **Architect**, then CEO
   spend.
