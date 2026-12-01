---
status: proposed
date: 2026-12-01
deciders: architect
consulted: team lead
informed: team lead, CEO
supersedes:
superseded-by:
---

# 0002 — Render the B reel with Pillow and ffmpeg from sidecar word timings

## Context and problem statement

On 2026-12-01 the CEO picked option B, "Grafik vuruşlar", for the daily vertical clip (issue
#66, `docs/design/reel/spec.md`). B needs four things the pipeline lacks. It needs word timings
for the karaoke captions, because `tools/transcribe.py` runs with `word_timestamps=False`. It
needs a caption correction source, because burned-in captions show Whisper's name errors. It
needs a renderer that can draw a pill under the current word and animated beat cards. And
`clip.json` needs a contract for `hook`, `topic`, `beats` and caption fixes, which an LLM
routine (içerik, 07:36) writes every day. The clip must be online before distribution at 08:41.
This ADR settles spec §10 items 2–4.

## Decision drivers

- No spend, and no new runtime in a Python repository. Nothing new beyond ffmpeg and Pillow,
  which CI already installs.
- A bad `clip.json` must never cost the day's post or the transcript commit. Today
  `social.py` runs under `set -e` in `transcribe.yml`, and it calls `json.loads` on `clip.json`
  with no guard.
- Captions must match the audio (spec §8) and the transcript segments that beats snap to.
- The içerik routine reads the transcript every day, so the size of that file is a token cost.
- `audiogram.mp4` (1080×1920) is the asset that `distribute.py`, the release and ADR 0001's
  staleness gate already use.
- Unit tests run as bare `python3 -m unittest` on the light self-hosted runner, which has no
  Pillow or ffmpeg.

## Considered options

**Word timing**
1. **Whole-episode `word_timestamps=True` at transcription, written to a sidecar `words.json`.**
2. The same timings inline in `transcript.json` (a `words` array per segment).
3. Align only the clip window at render time.

**Caption correction**
4. **The glossary (`seo.fix_text`) always, plus an optional, validated `captions` override in
   `clip.json`.**
5. Glossary growth only.
6. Whisper `hotwords` or `initial_prompt` built from `notes.md`.

**Renderer**
7. **Pillow draws every text and card layer; ffmpeg composes and encodes. This becomes a new
   `tools/reel.py`, called from `social.py`.**
8. ffmpeg `subtitles` (libass ASS karaoke `\k`) plus Pillow cards, as the spec sketched.
9. Remotion (React with headless Chromium).

## Decision outcome

Chosen: **1, 4 and 7**. Together they are the simplest combination that delivers B in the
existing CI with no new dependency, and every failure in them degrades to a lesser clip, not to
no clip.

### Word timing (option 1)

- `transcribe.py` runs with `word_timestamps=True`. It also writes `episodes/<date>/words.json`:
  `{"date", "segments": [{"start", "words": [[start, end, "text"], …]}, …]}`.
  - The file has one entry per `transcript.json` segment, in the same order.
  - `start` repeats the segment start, so a mismatch can be detected.
  - The writer uses compact separators and one segment per line, about 55 KB for a 17-minute
    episode.
- `transcript.json` keeps its shape. Its consumers (`seo.load_segments`, `social.segments`,
  `build.py`, `pages.py`, the `transcribe.yml` picker and `olcum`) are unaffected.
- A missing `words.json`, or one that does not match, gives phrase-chunk highlighting (spec §5).
  This covers every episode transcribed before slice 1.
- The renderer and the `beats` snap read segments from `transcript.json` only.
- Cost: `word_timestamps` adds a cross-attention alignment pass to every 30-s window. Our
  **estimate** is +10–25% on the publish-path run, which takes 8–10 min today
  (`gh run list`, 2026-11-26 to 12-01). Slice 1 confirms this from its first production run.
  Word timestamps can also move segment boundaries slightly. This applies only to new
  transcripts, because existing ones are not re-run.

### Caption correction (option 4)

1. Caption text is first corrected with `seo.fix_text`, the same correction the site uses.
   Recurring misspellings, such as "Antropic", "o deyi" and "regulasyon", are fixed by adding
   rows to `tools/glossary.json` in a normal PR.
2. For a name that appears for the first time today, içerik may add
   `"captions": [{"at": <segment start>, "text": "<corrected text>"}]` to `clip.json`.
   - `at` is snapped like a beat `at`.
   - An override is accepted only if the segment lies inside the clip window and a `difflib`
     token diff against the glossary text changes at most `max(2, 25%)` of the segment's
     tokens. This lets the override fix names but not rewrite the segment. Measured on the
     2026-12-01 segments: the three real fixes change 1/5, 3/13 and 1/16 tokens, so all pass.
     A character-ratio rule was rejected because it penalises short segments.
   - A rejected override is logged and the segment keeps its glossary text.
3. Corrected tokens are mapped onto Whisper's words with a `difflib` token diff. A replaced span
   takes the time span of the words it replaces, split in proportion to character count.

### Renderer (option 7)

- `tools/reel.py` holds two kinds of code:
  - Pure logic, using only the standard library: `clip.json` parsing and validation, caption
    tokens and line breaking (≤ 2 lines of ≤ 24 characters, each chunk shown ≥ 0.7 s), beat
    snapping, the phrase-chunk fallback, a Turkish upper-case helper and the timeline of
    visual states.
  - The drawing code, which imports Pillow and ffmpeg lazily.
- Pillow draws each **visual state** as a 1080×1920 RGBA PNG. A new state starts at each word
  boundary and at each card pop-in or exit frame. Because Pillow both measures and draws the
  text, the pill and the underline positions use the font that was actually loaded.
- ffmpeg reads these states through an ffconcat list with per-state durations and overlays them
  on three layers it draws itself: the background, `showwaves` and the progress bar. It then
  encodes `audiogram.mp4`, H.264/AAC 30 fps, with a 0.5-s audio fade.
- The output keeps its name `audiogram.mp4`. `quote.png` is unchanged.
- The ffconcat route is the default, not a verified fact. Its acceptance bounds are:
  - a 60-s render on `ubuntu-latest` in ≤ 2 min;
  - every word and card change within one frame (33 ms) of its computed time.

  If ffconcat misses these, the fallback is a raw RGBA pipe at 30 fps from the same state
  renderer, with no contract change.
- Fonts come from apt `fonts-inter`. The weights are tried in the order Black, then ExtraBold,
  then Bold, then DejaVu Bold, and a fallback is logged.
- Icons are 12 alpha-mask PNGs (128 px source) at `assets/reel/icons/<key>.png`, tinted at render
  time and drawn at 132 px (beat card), 120 px (chapter card) or 84 px (recap list). Source SVGs may be committed beside them, but CI never rasterises SVG.
- This departs from the spec's wording. libass `\k` karaoke only changes the fill colour, so it
  cannot draw the per-word pill that spec §8 requires.

### `clip.json` contract

`{"start", "duration", "quote", "quote_time", "hook"?, "topic"?, "beats"?, "captions"?}`.
`next` is C-only and is not part of this contract. Every field is validated on its own. An
invalid field falls back to its default and is logged. The file is never fatal.

The spec's character limits (`hook` 32, `topic` 28, `value` 12, `label` 44, `tag` 12) are the
prompt's target, not a reject rule, because overshooting a limit is the likeliest daily LLM
error. The renderer shrinks the font to a floor and rejects a text field only when it still
does not fit its box: the hook at 88 px in 3 lines, `topic` and `value` in 1 line, `label` in
2 lines. It never truncates.

| Field | Rule | When missing or invalid |
|---|---|---|
| file | parse error or not an object | defaults for every field (spec §5, "No `clip.json`") |
| `start` | number, clamped to [0, episode duration − `duration`] | 30 |
| `duration` | number, clamped to 45–60 | 60 |
| `hook` | string; fits its box (see below) | A: the episode title shortened to 32; B: the first beat is the hook |
| `topic` | string; fits one line | `hook`; with neither, B renders as A |
| `beats[]` | 2–4 items, with spec §4's rules: `kind`, a non-empty `value`, ≥ 6 s apart, shown 3.5 s, never after `duration − 3`, unknown `icon` → no icon. Spec §4's lengths (value ≤ 12, label ≤ 44, tag ≤ 12) are guidance for the content routine, not checked: the renderer checks fit. A beat whose value or label does not fit its card is dropped; a tag that does not fit is dropped and the beat is kept | an invalid beat is dropped and logged; < 2 valid beats → A |
| `captions[]` | as above | the item is dropped and the glossary text is kept |

**`at` is episode time.** Every `at` (beats and captions) is the segment `start` copied verbatim
from `transcript.json`. The renderer subtracts `start` and snaps to the nearest segment start
within 0.5 s. This departs from the spec's clip-relative `at`: copying the number removes an
LLM subtraction step that would otherwise drop beats silently.

**Degrade ladder in `social.py`.** B is tried first. If B raises, the clip is rendered as A. If
A raises, today's static audiogram code, kept as `legacy_audiogram`, is used. If even that
fails, `social.py` exits non-zero. `transcribe.yml` then marks that date `::error::`, skips its
upload and continues with the other dates and the transcript commit. ADR 0001's staleness gate
then keeps `distribute.py` from posting a stale clip.

**Ordering.** The içerik prompt change ships as a separate, last slice. Without the new fields
the renderer produces A, so each slice is safe to merge alone. The prompt points içerik to
`transcript.json` for segment starts. `transcript.md` has only paragraph markers, about 45 s
apart.

### Consequences

**Good**
- B ships with no spend and no new runtime. The one renderer is unit-testable without a GPU,
  Node or a browser.
- Every older episode and every bad `clip.json` still yields a clip. The transcript commit no
  longer depends on the renderer.
- The site and the clip share one correction path.

**Bad / cost**
- Every new episode adds about 55 KB (`words.json`) to git, about 20 MB a year.
- The publish-path transcription gets slower (estimate +1–2.5 min).
- The repo now maintains its own text layout, card animation and an icon set of 12 PNGs.
- The ffconcat timing is unproven until slice 2 measures it.
- A name that is new today and that içerik does not override still shows Whisper's spelling.

**Neutral**
- The spec's ASS approach and its clip-relative `at` are superseded here. Spec §10 points to
  this ADR.

### Confirmation

- `tests/test_reel.py` covers validation, snapping, the caption diff mapping, line breaking,
  phrase chunks, Turkish upper case and every row of the degrade ladder. It uses only the
  standard library, so it runs in `tests.yml`.
- A render smoke test is skipped unless Pillow and ffmpeg are present. It asserts 1080×1920,
  30 fps and the duration.
- Before merge, each renderer slice is checked locally:
  `python3 tools/social.py --date <recent date> --clip <scratch clip.json>`, where `--clip` is a
  new flag that reads a file outside `episodes/`. The check runs on a real episode and its
  committed transcript, and the frames are checked against the acceptance bounds.
- After merge, `transcribe.yml` (which checks out `master`) is dispatched for yesterday's date.
  That re-uploads yesterday's release assets. Distribution posts only today's date, so nothing
  is posted. The check records the runner's render time and the font file the log names.
- Review rejects any Node or Chromium dependency and any new pip package in `transcribe.yml`.

## Pros and cons of the options

### Word timing
- **1 (sidecar):** good, because the timings come from the same pass as the segments, and
  `transcript.json` and its readers do not change; bad, because it adds a second file to keep in
  step (guarded by `start`) and slows transcription.
- **2 (inline):** good, because it is one atomic file; bad, because `transcript.json` grows
  about 4× (36 KB → about 140 KB with `indent=1`), and içerik reads that file daily for segment
  starts.
- **3 (clip window at render):** good, because the publish path does not slow down; bad,
  because re-transcribing gives different segments and text than the ones beats snap to, and
  aligning the existing text appears to need either faster-whisper internals (unverified in
  1.2.1) or a new aligner such as whisperX with torch.

### Caption correction
- **4:** good, because today's new names are fixed where they are most visible and the
  similarity bound limits rewrites; bad, because it adds one optional contract field.
- **5:** good, because it is deterministic and also fixes the site; bad, because it is reactive,
  so a new name shows wrong on day one, and a daily LLM edit of regexes could break the build.
- **6:** good, because it fixes the source; bad, because it changes the whole transcript in ways
  we cannot verify, has a hallucination risk, and `initial_prompt` probably affects only the first
  window when `condition_on_previous_text=False` (unverified). It is worth a later trial, outside #66.

### Renderer
- **7:** good, because it uses one text engine, an exact pill and underline, no new
  dependency, and an estimated 1–2 min render; bad, because we own the layout code.
- **8:** good, because libass does the karaoke timing; bad, because there is no per-word pill
  (spec §8) and its metrics differ from the Pillow cards.
- **9:** good, because it gives the smoothest motion; bad, because it adds Node and Chromium to
  a Python repository, is a stack deviation, renders slowest, and its free licence holds only
  while the company has ≤ 3 employees.

## More information

Versions looked up on 2026-12-01 (constitution §4): `faster-whisper 1.2.1` and `pillow 13.0.0`
(PyPI, both unpinned in `transcribe.yml`), `remotion 4.0.548` (npm, not adopted). Links: issue
#66, `docs/design/reel/spec.md` §4, §5, §8 and §10, ADR 0001 (distribution and the staleness
gate).

**Implementation slices** (owner: devops-engineer; one sub-issue each under #66; merged in
order):

1. **Word timings and glossary.**
   - Files: `tools/transcribe.py` (`word_timestamps=True`, writes `words.json`),
     `tools/glossary.json` (Antropic, o deyi→Amodei, regulasyon), `tests/test_transcribe.py`
     (the `words.json` writer on fake segments) and `tests/test_seo.py` (the new glossary rows).
   - Verify with the next publish-path run: `words.json` is committed and the runtime delta is
     recorded on the issue.
2. **Renderer A and the degrade ladder.**
   - Files: `tools/reel.py` (contract parsing, captions, phrase chunks, states, A drawing,
     ffmpeg), `tools/social.py` (calls reel, `legacy_audiogram`, never fatal on `clip.json`),
     `.github/workflows/transcribe.yml` (per-date error isolation, `tools/reel.py` in `paths`)
     and `tests/test_reel.py`. `social.py` also gets the `--clip` flag.
   - Verify with the local smoke render before merge and the dispatch after merge
     (Confirmation).
3. **B layer.**
   - Files: `tools/reel.py` (beats validation and snapping, the topic card, beat cards with
     pop-in and exit, the recap end card, the `captions` override), `assets/reel/icons/*.png`
     (12 glyphs, no third-party marks) and `tests/test_reel.py`.
   - Verify before merge with a local render from a scratch `clip.json` with three beats,
     passed with `--clip`, never committed to `episodes/`. The first production B clip comes
     from slice 4.
4. **İçerik prompt.**
   - Files: `agents/icerik.md` step 4 (`hook`, `topic`, `beats`, `captions`, a duration of
     45–60, `at` from `transcript.json`) and `agents/routines.json` if needed.
   - İçerik writes `clip.json` every day, including the default start. Step 5's single commit
     always includes it, because today it is written only when the start is not 30 s, and on
     those days the clip would always render as A.
   - Apply it to the live cloud routine with `RemoteTrigger update`, sending the full
     `session_context` and ccr.
   - Verify with `python tools/check_routines.py <list dump>`, then the next day's clip.
