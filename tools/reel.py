#!/usr/bin/env python3
"""Option A and B reel renderers: kinetic word captions, hook, moving waveform, progress bar and,
for B, graphic beat cards.

ADR 0002 (docs/adr/0002-reel-renderer.md), spec docs/design/reel/spec.md. Output is a 1080x1920,
30 fps H.264/AAC mp4. Pillow draws one RGBA PNG per visual state (a new state at every word
boundary and at hook/end-card changes); ffmpeg reads them through an ffconcat list and overlays
them on the background, `showwaves` and the progress bar it draws itself.

The first half of this file is pure standard-library logic (clip.json parsing, caption tokens,
line breaking, the timeline). Pillow and ffmpeg are used only from `render` down.
"""
import difflib
import json
import math
import re
import shutil
import subprocess
import textwrap
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
W, H, FPS = 1080, 1920, 30
BG, INK, MUTED, ACCENT = "#0e1117", "#f3efe6", "#9aa0ad", "#f59e0b"
SURFACE, TRACK = "#161b24", "#262c38"
TR_MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz",
             "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
DEFAULT_START, DEFAULT_DUR = 30.0, 60.0
HOOK_END, END_CARD = 2.5, 3.0          # seconds: hook shown 0-2.5, end card the last 3
FIRST_HOLD = 0.3                        # frame 0 stays static for its first 0.3 s
MAX_LINES, MAX_CHARS, MIN_SHOWN = 2, 24, 0.7
SAFE_L, SAFE_R = 60, 940                # spec safe content box x 60-940 (880 px wide)
CX = (SAFE_L + SAFE_R) // 2             # 500: centre of the safe box, not of the frame
CAP_PX, CAP_PAD = 64, 14                # spec 8: captions >= 64 px; highlight pad each side
CAP_MAX_W = SAFE_R - SAFE_L - 2 * CAP_PAD
CARD_SECS, BEAT_GAP, MAX_BEATS = 3.5, 6.0, 4   # spec 4: a card shows 3.5 s; beats >= 6 s apart
POP_F, FADE_F = 8, 6                    # spec 6: pop-in 8 frames, exit fade 6 frames
BEAT_KINDS = ("number", "term", "chapter")
ICON_KEYS = ("pause", "shield", "scales", "users", "chip", "clock", "chart-up", "chart-down", "money",
             "lock", "globe", "rocket")
ICON_DIR = ROOT / "assets" / "reel" / "icons"
LOG = []


class NoBeats(Exception):
    """B cannot be drawn (fewer than 2 beats fit); the ladder degrades to A."""


def log(msg):
    LOG.append(msg)
    try:
        print(f"reel: {msg}")
    except UnicodeEncodeError:  # a console that cannot show Turkish letters must not fail a render
        print(f"reel: {msg}".encode("ascii", "replace").decode())


# ---------- pure logic ----------

def tr_date(iso):
    d = datetime.fromisoformat(iso)
    return f"{d.day} {TR_MONTHS[d.month - 1]} {d.year}"


def tr_upper(s):
    """Turkish upper case: i -> İ, ı -> I (str.upper() gets both wrong)."""
    return s.replace("i", "İ").replace("ı", "I").upper()


def short_title(title, limit=32):
    return textwrap.shorten(title, limit, placeholder="…")


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def parse_clip(raw, title="", episode_duration=None, segments=()):
    """Validate clip.json text (or None). Every field falls back on its own; never raises.

    Returns the spec: start, duration, quote, quote_time, hook, topic, captions
    (`captions` is a list of {"at": snapped segment start, "text"}).
    """
    spec = {"start": DEFAULT_START, "duration": DEFAULT_DUR, "quote": "", "quote_time": "",
            "hook": short_title(title) if title else "", "hook_given": False, "topic": "",
            "captions": [], "beats": []}
    data = None
    if raw is not None:
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            log("clip.json is not a JSON object; defaults used")
            data = None
    data = data or {}
    d = _num(data.get("duration"))
    if d is None:
        if "duration" in data:
            log("clip.json duration invalid; 60 used")
    else:
        spec["duration"] = min(60.0, max(45.0, d))
    s = _num(data.get("start"))
    if s is None:
        if "start" in data:
            log("clip.json start invalid; 30 used")
    else:
        spec["start"] = s
    hi = (episode_duration - spec["duration"]) if episode_duration else None
    if hi is not None:
        spec["start"] = min(spec["start"], max(0.0, hi))
    spec["start"] = max(0.0, spec["start"])
    for k in ("quote", "quote_time", "topic"):
        if isinstance(data.get(k), str):
            spec[k] = data[k].strip()
        elif k in data:
            log(f"clip.json {k} is not a string; ignored")
    if isinstance(data.get("hook"), str) and data["hook"].strip():
        spec["hook"], spec["hook_given"] = data["hook"].strip(), True
    elif "hook" in data:
        log("clip.json hook invalid; episode title used")
    try:
        from seo import fix_text as fix
    except ImportError:  # tools/ not importable: compare against the raw text
        def fix(t):
            return t
    spec["captions"] = valid_captions(data.get("captions"), spec, segments, fix)
    spec["beats"] = valid_beats(data.get("beats"), spec, segments)
    return spec


def valid_beats(items, spec, segments):
    """Beats for B (spec 4, ADR 0002): 2-4, `at` = episode time snapped to a segment start, >= 6 s
    apart, shown 3.5 s and gone before the end card. An invalid beat is dropped and logged.
    Text length is the prompt's target, not a rule here: the drawing code fits or rejects it."""
    if items is None:
        return []
    if not isinstance(items, list):
        log("clip.json beats is not a list; ignored")
        return []
    starts = [s["start"] for s in segments]
    ok = []
    for it in items:
        why = None
        if not isinstance(it, dict):
            why = "not an object"
        elif it.get("kind") not in BEAT_KINDS:
            why = "unknown kind"
        elif not isinstance(it.get("value"), str) or not it["value"].strip():
            why = "no value"
        elif it.get("label") is not None and not isinstance(it["label"], str):
            why = "label is not a string"
        elif _num(it.get("at")) is None:
            why = "at is not a number"
        else:
            at = snap(_num(it["at"]), starts)
            t = None if at is None else at - spec["start"]
            if at is None:
                why = "at is not a transcript segment start"
            elif t < 0:
                why = "before the clip window"
            elif t + CARD_SECS > spec["duration"] - END_CARD:
                why = "too late: the card would overlap the end card"
        if why:
            log(f"beat dropped ({why}): {it!r}")
            continue
        icon = it.get("icon")
        if icon is not None and icon not in ICON_KEYS:
            log(f"beat icon {icon!r} unknown; no icon")
            icon = None
        tag = it.get("tag") if isinstance(it.get("tag"), str) and it["tag"].strip() else None
        ok.append({"at": at, "t": t, "kind": it["kind"], "value": it["value"].strip(),
                   "label": (it.get("label") or "").strip(), "tag": tag.strip() if tag else None, "icon": icon})
    out = []
    for b in sorted(ok, key=lambda b: b["t"]):
        if out and b["t"] - out[-1]["t"] < BEAT_GAP:
            log(f"beat at {b['at']} dropped: under {BEAT_GAP:g} s after the previous beat")
        elif len(out) == MAX_BEATS:
            log(f"beat at {b['at']} dropped: more than {MAX_BEATS} beats")
        else:
            out.append(b)
    return out


def wants_b(spec):
    """B needs 2+ valid beats and a hook or a topic (ADR 0002); otherwise the clip is A."""
    return len(spec.get("beats") or []) >= 2 and bool(spec.get("hook_given") or spec.get("topic"))


def snap(at, starts, tol=0.5):
    """Nearest segment start within `tol` seconds of `at`, else None."""
    best = None
    for s in starts:
        if abs(s - at) <= tol and (best is None or abs(s - at) < abs(best - at)):
            best = s
    return best


def norm(tok):
    return re.sub(r"[^\w]+", "", tok.lower())


def changed_tokens(a, b):
    """Number of tokens that differ between two token lists (difflib)."""
    sm = difflib.SequenceMatcher(None, [norm(t) for t in a], [norm(t) for t in b], autojunk=False)
    return sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in sm.get_opcodes() if op != "equal")


def valid_captions(items, spec, segments, fix=lambda t: t):
    """Accept an override only inside the clip window and when it changes <= max(2, 25%) tokens."""
    out = []
    if items is None:
        return out
    if not isinstance(items, list):
        log("clip.json captions is not a list; ignored")
        return out
    starts = [s["start"] for s in segments]
    for it in items:
        ok = isinstance(it, dict) and _num(it.get("at")) is not None and isinstance(it.get("text"), str)
        at = snap(it["at"], starts) if ok else None
        if at is None:
            log(f"caption override dropped: {it!r}")
            continue
        seg = next(s for s in segments if s["start"] == at)
        if not (spec["start"] <= at < spec["start"] + spec["duration"]):
            log(f"caption override at {at} dropped: outside the clip window")
            continue
        base, new = fix(seg["text"]).split(), it["text"].split()
        if not new or changed_tokens(base, new) > max(2, 0.25 * len(base)):
            log(f"caption override at {at} dropped: changes too many tokens")
            continue
        out.append({"at": at, "text": it["text"].strip()})
    return out


def phrase_chunks(text, start, end):
    """Segment without word timing: chunks of 2-3 words timed in proportion to characters."""
    words = text.split()
    sizes, n = [], len(words)
    while n > 0:
        k = 2 if n in (2, 4) else min(3, n)
        sizes.append(k)
        n -= k
    chunks, i = [], 0
    for k in sizes:
        chunks.append(" ".join(words[i:i + k]))
        i += k
    total = sum(len(c) for c in chunks) or 1
    out, t = [], start
    for c in chunks:
        e = t + (end - start) * len(c) / total
        out.append((t, e, c))
        t = e
    return out


def map_words(wwords, corrected):
    """Put corrected tokens on Whisper's word timings (ADR 0002, caption correction 3).

    `wwords` is [[start, end, text], ...], `corrected` a string. A replaced span takes the time
    span of the words it replaces, split in proportion to character count.
    """
    toks = corrected.split()
    a = [norm(w[2]) for w in wwords]
    b = [norm(t) for t in toks]
    out = []

    def spread(t0, t1, items):
        total = sum(len(x) for x in items) or 1
        t = t0
        for x in items:
            e = t + (t1 - t0) * len(x) / total
            out.append([t, e, x])
            t = e

    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                out.append([wwords[i1 + k][0], wwords[i1 + k][1], toks[j1 + k]])
        elif op in ("replace",):
            spread(wwords[i1][0], wwords[i2 - 1][1], toks[j1:j2])
        elif op == "insert":
            if out:  # borrow time from the preceding word
                prev = out.pop()
                spread(prev[0], prev[1], [prev[2]] + toks[j1:j2])
            else:
                nxt = wwords[i1] if i1 < len(wwords) else [0, 0.3, ""]
                spread(nxt[0], nxt[0] + 0.3, toks[j1:j2])
    return [tuple(x) for x in out]


def build_units(segments, words_doc, start, dur, fix=lambda t: t, overrides=()):
    """Caption units [(start, end, text)] in clip time. A unit is a word, or a 2-3 word chunk
    when the segment has no (matching) word timing."""
    over = {o["at"]: o["text"] for o in overrides}
    wsegs = (words_doc or {}).get("segments") or []
    units = []
    for i, seg in enumerate(segments):
        if seg["end"] <= start or seg["start"] >= start + dur:
            continue
        text = over.get(seg["start"]) or fix(seg["text"])
        w = wsegs[i] if i < len(wsegs) and abs(wsegs[i].get("start", -1) - seg["start"]) < 0.01 else None
        if w and w.get("words"):
            segunits = map_words(w["words"], text)
        else:
            segunits = phrase_chunks(text, seg["start"], seg["end"])
        for s, e, t in segunits:
            if e <= start or s >= start + dur:
                continue
            units.append((max(0.0, s - start), min(dur, e - start), t))
    return units


def make_pages(units, width=None):
    """Group units into caption pages of <= 2 lines of <= 24 characters.

    A page is {"start", "end", "lines": [[unit_index, ...], ...]}. The first page is shown from
    frame 0. A page ends when the next starts, or 0.5 s after its last word (>= 0.7 s shown).
    """
    pages, lines, line, used = [], [], [], 0
    first = 0

    def flush():
        nonlocal lines, line, used, first
        if line:
            lines.append(line)
        if lines:
            idx = [i for ln in lines for i in ln]
            pages.append({"lines": lines, "first": idx[0], "last": idx[-1]})
        lines, line, used = [], [], 0

    for i, (_s, _e, t) in enumerate(units):
        n = len(t)
        extra = n + (1 if line else 0)
        too_wide = bool(width and line and width(" ".join(units[j][2] for j in line + [i])) > CAP_MAX_W)
        if line and (used + extra > MAX_CHARS or too_wide):
            lines.append(line)
            line, used = [], 0
            extra = n
            if len(lines) == MAX_LINES:
                flush()
        line.append(i)
        used += extra
    flush()
    for k, p in enumerate(pages):
        p["start"] = 0.0 if k == 0 else units[p["first"]][0]
        nxt = units[pages[k + 1]["first"]][0] if k + 1 < len(pages) else None
        end = max(units[p["last"]][1] + 0.5, p["start"] + MIN_SHOWN)
        p["end"] = min(nxt, end) if nxt is not None else end
    return pages


def state_at(t, units, pages, dur):
    """Hashable visual state at time t: (hook_on, end_on, page, current unit)."""
    page = next((k for k, p in enumerate(pages) if p["start"] <= t < p["end"]), None)
    cur = None
    if page is not None:
        p = pages[page]
        inside = [i for ln in p["lines"] for i in ln if units[i][0] <= t]
        cur = inside[-1] if inside else None
    return (t < HOOK_END, t >= dur - END_CARD, page, cur)


def timeline(units, pages, dur, state=None, extra=()):
    """[(start, duration, state)]: a new entry only where the visual state changes.
    `state(t)` and `extra` (more change marks) are B's hooks; A uses state_at."""
    state = state or (lambda t: state_at(t, units, pages, dur))
    marks = {0.0, dur, HOOK_END, dur - END_CARD}
    marks.update(round(m, 6) for m in extra)
    for p in pages:
        marks.update((p["start"], p["end"]))
    marks.update(u[0] for u in units)
    ts = sorted(m for m in marks if 0.0 <= m <= dur)
    ts = [t for t in ts if t == 0.0 or t >= FIRST_HOLD]
    out = []
    for a, b in zip(ts, ts[1:]):
        if b - a < 1e-6:
            continue
        st = state(a + 1e-6)
        if out and out[-1][2] == st:
            out[-1] = (out[-1][0], out[-1][1] + (b - a), st)
        else:
            out.append((a, b - a, st))
    return out


def card_anim(t, t0, t1, pop=True):
    """Card animation at time t: ("in", frame) pop-in, ("out", frame) exit fade, or None."""
    f = math.floor((t - t0) * FPS + 1e-3)
    if pop and 0 <= f < POP_F:
        return ("in", f)
    g = math.floor((t - (t1 - FADE_F / FPS)) * FPS + 1e-3)
    return ("out", min(g, FADE_F - 1)) if g >= 0 else None


def beat_plan(beats, dur, topic=True):
    """Windows of the B cards in clip time: an optional topic card and one window per beat."""
    wins = [(i, max(b["t"], HOOK_END), b["t"] + CARD_SECS) for i, b in enumerate(beats)]
    topic_win = None
    if topic:
        t1 = min(HOOK_END + CARD_SECS, wins[0][1] if wins else dur - END_CARD)
        if t1 - HOOK_END >= 0.8:
            topic_win = (HOOK_END, t1)
    return {"topic": topic_win, "beats": wins}


def plan_marks(plan):
    """Times where a card starts, ends or animates: the timeline needs a state at each."""
    marks = [HOOK_END - FADE_F / FPS + k / FPS for k in range(FADE_F + 1)]
    wins = list(plan["beats"]) + ([(None,) + tuple(plan["topic"])] if plan["topic"] else [])
    for _i, t0, t1 in wins:
        marks += [t0, t1] + [t0 + k / FPS for k in range(POP_F + 1)]
        marks += [t1 - FADE_F / FPS + k / FPS for k in range(FADE_F + 1)]
    return marks


def state_b(t, units, pages, dur, plan):
    """Hashable B state at t: (phase, beat index, card animation, caption page, current word)."""
    _h, end_on, page, cur = state_at(t, units, pages, dur)
    if end_on:
        return ("end", None, None, page, cur)
    if t < HOOK_END:
        return ("hook", None, card_anim(t, 0.0, HOOK_END, pop=False), page, cur)
    for i, t0, t1 in plan["beats"]:
        if t0 <= t < t1:
            return ("beat", i, card_anim(t, t0, t1), page, cur)
    tw = plan["topic"]
    if tw and tw[0] <= t < tw[1]:
        return ("topic", None, card_anim(t, tw[0], tw[1]), page, cur)
    return ("line", None, None, page, cur)


def keywords(text_sources):
    """Words worth emphasis: those named in the hook/topic (5+ letters); digits are added per word."""
    return {norm(w) for s in text_sources for w in s.split() if len(norm(w)) >= 5}


# ---------- drawing ----------

FONT_FILES = {
    "black": ["Inter-Black", "Inter-ExtraBold", "Inter-Bold"],
    "bold": ["Inter-Bold", "Inter-SemiBold", "Inter-ExtraBold"],
    "regular": ["Inter-Medium", "Inter-Regular"],
}
FONT_DIRS = ["/usr/share/fonts/truetype/inter", "/usr/share/fonts/opentype/inter"]
FONT_LAST = {"black": ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"],
             "bold": ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"],
             "regular": ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf"]}


def caption_pages(units):
    """Caption pages broken by measured width at the fixed caption size."""
    from PIL import ImageFont
    f = ImageFont.truetype(font_path("black"), CAP_PX)
    return make_pages(units, f.getlength)


def split_wide(units, width):
    """Split a multi-word unit that is wider than the caption column into its words, sharing its
    time by letter count (phrase chunks of long words would otherwise leave the safe box)."""
    out = []
    for s, e, t in units:
        ws = t.split()
        if len(ws) < 2 or width(t) <= CAP_MAX_W:
            out.append((s, e, t))
            continue
        total, cur = sum(len(w) for w in ws), s
        for w in ws:
            nxt = cur + (e - s) * len(w) / total
            out.append((cur, nxt, w))
            cur = nxt
    return out


def fit_units(units):
    from PIL import ImageFont
    return split_wide(units, ImageFont.truetype(font_path("black"), CAP_PX).getlength)


def font_path(kind):
    cands = [f"{d}/{n}{ext}" for n in FONT_FILES[kind] for d in FONT_DIRS for ext in (".ttf", ".otf")]
    for p in cands + FONT_LAST[kind]:
        if Path(p).exists():
            if not Path(p).name.startswith("Inter"):
                log(f"font fallback for {kind}: {p}")
            return p
    raise RuntimeError("no usable font found; install fonts-inter or fonts-dejavu")


def wrap_fit(text, font, max_w, max_lines):
    """Greedy wrap by measured width; None when it needs more than max_lines."""
    lines, cur = [], ""
    for w in text.split():
        trial = f"{cur} {w}".strip()
        if font.getlength(trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines or any(font.getlength(ln) > max_w for ln in lines):
        return None
    return lines


def fit_block(text, path, sizes, max_w, max_lines):
    from PIL import ImageFont
    for sz in sizes:
        f = ImageFont.truetype(path, sz)
        lines = wrap_fit(text, f, max_w, max_lines)
        if lines:
            return f, lines
    return None


class Painter:
    """Draws one visual state as a full-frame RGBA PNG."""

    def __init__(self, units, pages, spec, ep, dur):
        from PIL import ImageFont
        self.units, self.pages, self.dur = units, pages, dur
        self.black, self.reg = font_path("black"), font_path("regular")
        hook = spec.get("hook") or short_title(ep["title"])
        self.hook = fit_block(hook, self.black, range(112, 87, -4), SAFE_R - SAFE_L, 3)
        if not self.hook:
            log("hook does not fit; episode title used")
            self.hook = fit_block(short_title(ep["title"]), self.black, range(112, 71, -4), SAFE_R - SAFE_L, 3) \
                or fit_block(short_title(ep["title"], 20), self.black, [64], SAFE_R - SAFE_L, 3)
        topic = spec.get("topic") or spec.get("hook") or short_title(ep["title"])
        self.topic = fit_block(topic, self.black, range(44, 27, -2), SAFE_R - SAFE_L, 2) \
            or fit_block(short_title(topic, 28), self.black, [28], SAFE_R - SAFE_L, 2)
        self.cap_size = CAP_PX
        self.cap = ImageFont.truetype(self.black, self.cap_size)
        self.label = ImageFont.truetype(self.reg, 34)
        self.small = ImageFont.truetype(self.reg, 28)
        self.brand = f"HAL’imiz Ne Olacak?  ·  {tr_date(ep['date'])}"
        self.keys = keywords([hook, topic])

    def draw(self, state, out):
        from PIL import Image, ImageDraw
        hook_on, end_on, page, cur = state
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.text((CX, 236), self.brand, font=self.label, fill=ACCENT, anchor="mt")
        if end_on:
            self.end_card(d)
        elif hook_on:
            self.centered(d, *self.hook, y=330, fill=INK, lh=1.12)
        else:
            self.centered(d, *self.topic, y=330, fill=ACCENT, lh=1.2)
        if page is not None:
            self.caption(d, self.pages[page], cur)
        d.text((CX, 1482), "Bölümler yapay zekâ yardımı ile hazırlanır", font=self.small, fill=MUTED, anchor="mt")
        im.save(out, "PNG", compress_level=1)

    @staticmethod
    def centered(d, font, lines, y, fill, lh):
        step = int(font.size * lh)
        for i, ln in enumerate(lines):
            d.text((CX, y + i * step), ln, font=font, fill=fill, anchor="mt")

    def end_card(self, d):
        from PIL import ImageFont
        big = ImageFont.truetype(self.black, 76)
        mid = ImageFont.truetype(self.black, 40)
        d.text((CX, 330), "Bölümün tamamı", font=self.label, fill=MUTED, anchor="mt")
        d.text((CX, 392), "halimiz.derinbay.com", font=big, fill=INK, anchor="mt")
        d.text((CX, 520), "Spotify  ·  Apple Podcasts  ·  YouTube", font=self.label, fill=MUTED, anchor="mt")
        d.text((CX, 600), "Takip et: @halimizpodcast", font=mid, fill=ACCENT, anchor="mt")

    def caption(self, d, page, cur):
        f, y0, step, gap, padx = self.cap, 1170, int(self.cap_size * 1.25), self.cap.getlength(" "), CAP_PAD
        for li, ln in enumerate(page["lines"]):
            texts = [self.units[i][2] for i in ln]
            total = sum(f.getlength(t) for t in texts) + gap * (len(texts) - 1)
            x, y = CX - total / 2, y0 + li * step
            for i, t in zip(ln, texts):
                w = f.getlength(t)
                key = any(ch.isdigit() for ch in t) or norm(t) in self.keys
                spoken = cur is not None and i <= cur
                if i == cur:
                    d.rounded_rectangle([x - padx, y - 4, x + w + padx, y + self.cap_size * 1.08], radius=16, fill=ACCENT)
                    color = BG
                elif spoken:
                    color = ACCENT if key else INK
                else:
                    color = MUTED
                d.text((x, y), t, font=f, fill=color)
                if key:  # emphasis is never colour alone: underline too
                    ul = BG if i == cur else (ACCENT if spoken else MUTED)
                    d.rectangle([x, y + self.cap_size * 1.02, x + w, y + self.cap_size * 1.02 + 5], fill=ul)
                x += w + gap


CARD_W, CARD_PAD, CARD_TOP = SAFE_R - SAFE_L, 64, 300
WAVE_A, WAVE_B = (850, 220), (1000, 120)   # (y, height) of the waveform in A and in B


def spaced(d, x, y, text, font, fill, sp):
    """Baseline-anchored text with letter spacing; returns its width."""
    x0 = x
    for ch in text:
        d.text((x, y), ch, font=font, fill=fill, anchor="ls")
        x += font.getlength(ch) + sp
    return x - sp - x0


def spaced_width(text, font, sp):
    return sum(font.getlength(c) for c in text) + sp * max(0, len(text) - 1)


def icon_image(key, size):
    """The alpha-mask icon tinted amber at `size` px, or None."""
    from PIL import Image
    f = ICON_DIR / f"{key}.png" if key else None
    if not f or not f.exists():
        return None
    mask = Image.open(f).convert("RGBA").getchannel("A").resize((size, size), Image.LANCZOS)
    im = Image.new("RGBA", (size, size), ACCENT)
    im.putalpha(mask)
    return im


class PainterB(Painter):
    """Option B: A's captions plus the hook card, a topic card, beat cards, a sticky topic line
    and a recap end card. Every card is pre-drawn as a layer; a beat that does not fit is dropped."""

    def __init__(self, units, pages, spec, ep, dur):
        super().__init__(units, pages, spec, ep, dur)
        self.bold = font_path("bold")
        self.beats = []
        for b in spec.get("beats", []):
            layer = self.beat_layer(b)
            if layer is not None:
                self.beats.append(dict(b, layer=layer))
        first = self.beats[0] if self.beats else None
        hook = spec.get("hook") if spec.get("hook_given") else ""
        self.hook_layer = self.hook_card(hook, first)
        topic = spec.get("topic") or hook
        self.topic_layer = self.topic_card(topic, first)
        self.line_layer = self.topic_line(topic) or (self.topic_line(hook) if hook != topic else None)
        self.end_layer = self.recap_layer()

    # -- layers --
    def card(self, tag, icon, blocks):
        """A surface card. `blocks` = [(font, lines, fill, line step ratio, gap after)]."""
        from PIL import Image, ImageDraw, ImageFont
        inner = CARD_W - 2 * CARD_PAD
        tagf = ImageFont.truetype(self.black, 30)
        tag = tr_upper(tag) if tag else None
        if tag and spaced_width(tag, tagf, 4) + 36 > inner:
            log(f"beat tag {tag!r} does not fit; no tag")
            tag = None
        y = 56
        plan = []
        if tag:
            plan.append(("tag", y))
            y += 70
        ic = icon_image(icon, 132)
        if ic:
            plan.append(("icon", y))
            y += 132 + 24
        for font, lines, fill, step, gap in blocks:
            sz = font.size
            base = y + int(0.74 * sz)
            plan.append(("text", base, font, lines, fill, int(sz * step)))
            y = base + int(sz * step) * (len(lines) - 1) + int(0.22 * sz) + gap
        h = y + 56 - blocks[-1][4]
        im = Image.new("RGBA", (CARD_W, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([0, 0, CARD_W - 1, h - 1], radius=36, fill=SURFACE, outline=(245, 158, 11, 140), width=3)
        for op in plan:
            if op[0] == "tag":
                w = spaced_width(tag, tagf, 4) + 36
                d.rounded_rectangle([CARD_PAD, op[1], CARD_PAD + w, op[1] + 48], radius=10, fill=ACCENT)
                spaced(d, CARD_PAD + 18, op[1] + 36, tag, tagf, BG, 4)
            elif op[0] == "icon":
                im.alpha_composite(ic, (CARD_PAD, op[1]))
            else:
                _k, base, font, lines, fill, step = op
                for i, ln in enumerate(lines):
                    d.text((CARD_PAD, base + i * step), ln, font=font, fill=fill, anchor="ls")
        return im

    def beat_layer(self, b):
        inner = CARD_W - 2 * CARD_PAD
        if b["kind"] == "chapter":
            lay = self.chapter(b.get("tag") or "KONU", b["value"], b.get("label", ""), b.get("icon"))
        else:
            vf = fit_block(b["value"], self.black, range(190 if b["kind"] == "number" else 150, 95, -6), inner, 1)
            lab = fit_block(b["label"], self.bold, range(50, 35, -2), inner, 2) if b.get("label") else (None, [])
            lay = None
            if vf and lab:
                blocks = [(vf[0], vf[1], INK, 1.0, 20)]
                if lab[1]:
                    blocks.append((lab[0], lab[1], INK, 1.22, 0))
                else:
                    blocks[0] = (vf[0], vf[1], INK, 1.0, 0)
                lay = self.card(b.get("tag"), b.get("icon"), blocks)
        if lay is None:
            log(f"beat at {b['at']} dropped: text does not fit its box")
        return lay

    def hook_card(self, hook, first):
        if hook:
            fb = fit_block(hook, self.black, range(112, 87, -4), CARD_W - 2 * CARD_PAD, 3)
            if fb:
                return self.card(None, first["icon"] if first else None, [(fb[0], fb[1], INK, 1.12, 0)])
            log("hook does not fit its card; the first beat is the hook")
        return first["layer"] if first else None

    def chapter(self, kicker, title, label, icon):
        """Unboxed title block: spaced amber kicker, big title, optional label, icon at the right."""
        from PIL import Image, ImageDraw, ImageFont
        ic = icon_image(icon, 120)
        fb = fit_block(title, self.black, range(96, 51, -4), CARD_W - (150 if ic else 0), 2)
        lb = fit_block(label, self.bold, range(44, 31, -2), CARD_W, 2) if label else (None, [])
        if not fb or not lb:
            return None
        kf = ImageFont.truetype(self.bold, 32)
        tsz = fb[0].size
        base = 28 + 22 + int(0.74 * tsz)
        step = int(tsz * 1.06)
        y = base + step * (len(fb[1]) - 1) + int(0.22 * tsz) + 30
        lstep = int(lb[0].size * 1.22) if lb[1] else 0
        lbase = y + int(0.74 * lb[0].size) if lb[1] else y
        h = (lbase + lstep * (len(lb[1]) - 1) + int(0.3 * lb[0].size)) if lb[1] else y
        im = Image.new("RGBA", (CARD_W, max(h, 130)), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        spaced(d, 0, 28, tr_upper(kicker), kf, ACCENT, 8)
        for i, ln in enumerate(fb[1]):
            d.text((0, base + i * step), ln, font=fb[0], fill=INK, anchor="ls")
        for i, ln in enumerate(lb[1]):
            d.text((0, lbase + i * lstep), ln, font=lb[0], fill=MUTED, anchor="ls")
        if ic:
            im.alpha_composite(ic, (CARD_W - 120, 0))
        return im

    def topic_card(self, topic, first):
        if not topic:
            return None
        return self.chapter("KONU", topic, "", first["icon"] if first else None)

    def topic_line(self, text):
        from PIL import Image, ImageDraw
        if not text:
            return None
        fb = fit_block(text, self.black, range(54, 35, -2), CARD_W - 34, 1)
        if not fb:
            return None
        f = fb[0]
        h = int(f.size * 1.25)
        im = Image.new("RGBA", (CARD_W, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 9, h - 1], fill=ACCENT)
        d.text((34, int(f.size * 0.98)), fb[1][0], font=f, fill=INK, anchor="ls")
        return im

    def recap_layer(self):
        """Left-aligned recap of the beats plus the call to action, drawn at (60, 300)."""
        from PIL import Image, ImageDraw, ImageFont
        beats = self.beats
        if not beats:
            return None
        row = 108 if len(beats) > 3 else 120
        im = Image.new("RGBA", (CARD_W, 560 + row * len(beats)), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.text((0, 30), "Bugün kısaca", font=ImageFont.truetype(self.bold, 36), fill=MUTED, anchor="ls")
        y = 62
        room = CARD_W - 120
        for b in beats:
            ic = icon_image(b.get("icon"), 84)
            if ic:
                im.alpha_composite(ic, (0, y + 6))
            vf = None
            for sz in range(76, 47, -4):
                f = ImageFont.truetype(self.black, sz)
                if f.getlength(b["value"]) <= room:
                    vf = f
                    break
            vf = vf or ImageFont.truetype(self.black, 48)
            d.text((120, y + 72), b["value"], font=vf, fill=INK, anchor="ls")
            left = room - vf.getlength(b["value"]) - 24
            for sz in (40, 36, 32, 28):
                lf = ImageFont.truetype(self.bold, sz)
                if b.get("label") and lf.getlength(b["label"]) <= left:
                    d.text((120 + vf.getlength(b["value"]) + 24, y + 72), b["label"], font=lf, fill=MUTED, anchor="ls")
                    break
            y += row
        y += 30
        d.text((0, y + 30), "Bölümün tamamı", font=ImageFont.truetype(self.bold, 36), fill=MUTED, anchor="ls")
        d.text((0, y + 30 + 70), "halimiz.derinbay.com", font=ImageFont.truetype(self.black, 70), fill=ACCENT,
               anchor="ls")
        d.text((0, y + 30 + 70 + 66), "Spotify  ·  Apple Podcasts  ·  YouTube", font=ImageFont.truetype(self.bold, 40),
               fill=INK, anchor="ls")
        lead = ImageFont.truetype(self.bold, 44)
        d.text((0, y + 30 + 70 + 66 + 66), "Takip et: ", font=lead, fill=INK, anchor="ls")
        d.text((lead.getlength("Takip et: "), y + 30 + 70 + 66 + 66), "@halimizpodcast",
               font=ImageFont.truetype(self.black, 44), fill=ACCENT, anchor="ls")
        return im.crop((0, 0, CARD_W, y + 30 + 70 + 66 + 66 + 20))

    # -- composition --
    @staticmethod
    def place(im, layer, top, anim):
        """Composite a card layer at x = 60 with the spec 6 motion: pop 0.92 -> 1 + fade, exit fade."""
        from PIL import Image
        a, sc = 1.0, 1.0
        if anim and anim[0] == "in":
            a = (anim[1] + 1) / POP_F
            sc = 0.92 + 0.08 * a
        elif anim and anim[0] == "out":
            a = 1 - (anim[1] + 1) / (FADE_F + 1)
        if sc != 1.0:
            layer = layer.resize((round(layer.width * sc), round(layer.height * sc)), Image.LANCZOS)
        if a < 1.0:
            layer = layer.copy()
            layer.putalpha(layer.getchannel("A").point(lambda v: int(v * a)))
        x = SAFE_L + (CARD_W - layer.width) // 2
        y = top + (int(layer.height / sc) - layer.height) // 2
        im.alpha_composite(layer, (x, y))

    def draw(self, state, out):
        from PIL import Image, ImageDraw
        phase, idx, anim, page, cur = state
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.text((SAFE_L, 236), self.brand, font=self.label, fill=ACCENT, anchor="lt")
        if phase == "end":
            if self.end_layer is not None:
                im.alpha_composite(self.end_layer, (SAFE_L, CARD_TOP))
        elif phase == "hook" and self.hook_layer is not None:
            self.place(im, self.hook_layer, CARD_TOP, anim)
        elif phase == "beat":
            self.place(im, self.beats[idx]["layer"], CARD_TOP, anim)
        elif phase == "topic" and self.topic_layer is not None:
            self.place(im, self.topic_layer, CARD_TOP + 30, anim)
        elif phase == "line" and self.line_layer is not None:
            self.place(im, self.line_layer, CARD_TOP + 30, None)
        if page is not None:
            self.caption(d, self.pages[page], cur)
        d.text((CX, 1482), "Bölümler yapay zekâ yardımı ile hazırlanır", font=self.small, fill=MUTED, anchor="mt")
        im.save(out, "PNG", compress_level=1)


def ffconcat(tl, paths):
    lines = ["ffconcat version 1.0"]
    for (_t, dur, _st), p in zip(tl, paths):
        lines += [f"file '{Path(p).as_posix()}'", f"duration {dur:.6f}"]
    lines.append(f"file '{Path(paths[-1]).as_posix()}'")  # concat demuxer drops the last duration
    return "\n".join(lines) + "\n"


def render(ep, audio, spec, segments, words_doc, out, workdir, fix=lambda t: t):
    """Render option A to `out`. Raises on any failure (the caller degrades)."""
    return _render(ep, audio, spec, segments, words_doc, out, workdir, fix, False)


def render_b(ep, audio, spec, segments, words_doc, out, workdir, fix=lambda t: t):
    """Render option B to `out`; raises NoBeats when fewer than 2 beats fit (the caller renders A)."""
    return _render(ep, audio, spec, segments, words_doc, out, workdir, fix, True)


def _render(ep, audio, spec, segments, words_doc, out, workdir, fix, b):
    start, dur = float(spec["start"]), float(spec["duration"])
    units = fit_units(build_units(segments, words_doc, start, dur, fix, spec.get("captions", [])))
    pages = caption_pages(units)
    if not units:
        log("no captions in the window; hook, waveform and end card only")
    if b:
        painter = PainterB(units, pages, spec, ep, dur)
        if len(painter.beats) < 2:
            raise NoBeats(f"{len(painter.beats)} usable beats")
        plan = beat_plan(painter.beats, dur, painter.topic_layer is not None)
        tl = timeline(units, pages, dur, lambda t: state_b(t, units, pages, dur, plan), plan_marks(plan))
    else:
        tl = timeline(units, pages, dur)
        painter = Painter(units, pages, spec, ep, dur)
    wave_y, wave_h = WAVE_B if b else WAVE_A
    wave_on = f":enable='lt(t,{dur - END_CARD})'" if b else ""
    frames = Path(workdir) / "states"
    frames.mkdir(parents=True, exist_ok=True)
    paths = []
    for n, (_t, _d, st) in enumerate(tl):
        p = frames / f"s{n:04d}.png"
        painter.draw(st, p)
        paths.append(p)
    lst = Path(workdir) / "states.ffconcat"
    lst.write_text(ffconcat(tl, paths), encoding="utf-8")
    bg, acc = BG.lstrip("#"), ACCENT.lstrip("#")
    chain = (
        f"color=c=0x{bg}:s={W}x{H}:r={FPS}:d={dur}[bg];"
        f"[0:a]asplit=2[a1][a2];"
        f"[a1]showwaves=s={SAFE_R - SAFE_L}x{wave_h}:mode=cline:colors=0x{acc}@0.9:rate={FPS}:scale=sqrt:draw=full,format=rgba[wave];"
        f"[bg][wave]overlay={SAFE_L}:{wave_y}:shortest=1{wave_on}[b1];"
        f"[1:v]fps={FPS},format=rgba[ov];"
        f"[b1][ov]overlay=0:0:eof_action=repeat[b2];"
        f"color=c=0x{TRACK.lstrip('#')}:s={SAFE_R - SAFE_L}x12:r={FPS}:d={dur}[trk];"
        f"color=c=0x{acc}:s={SAFE_R - SAFE_L}x12:r={FPS}:d={dur}[fill];"
        f"[trk][fill]overlay=x='-{SAFE_R - SAFE_L}+{SAFE_R - SAFE_L}*t/{dur}':y=0:shortest=1[bar];"
        f"[b2][bar]overlay={SAFE_L}:1452:shortest=1,format=yuv420p[v];"
        f"[a2]afade=t=out:st={dur - 0.5}:d=0.5[a]"
    )
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start}", "-t", f"{dur}", "-i", str(audio),
           "-f", "concat", "-safe", "0", "-i", str(lst),
           "-filter_complex", chain, "-map", "[v]", "-map", "[a]",
           "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-pix_fmt", "yuv420p", "-r", str(FPS),
           "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", "-t", f"{dur}", str(out)]
    subprocess.run(cmd, check=True)
    shutil.rmtree(frames, ignore_errors=True)
    return {"units": len(units), "states": len(tl), "caption_px": painter.cap_size}


def still(ep, spec, segments, words_doc, t, out, fix=lambda t: t):
    """One PNG frame (on the background colour) at clip time t, for review."""
    from PIL import Image
    dur = float(spec["duration"])
    units = fit_units(build_units(segments, words_doc, float(spec["start"]), dur, fix, spec.get("captions", [])))
    pages = caption_pages(units)
    painter = Painter(units, pages, spec, ep, dur)
    tmp = Path(out).with_suffix(".tmp.png")
    painter.draw(state_at(t, units, pages, dur), tmp)
    base = Image.new("RGBA", (W, H), BG)
    base.alpha_composite(Image.open(tmp))
    base.convert("RGB").save(out)
    tmp.unlink()
