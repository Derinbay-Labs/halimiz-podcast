#!/usr/bin/env python3
"""Option A reel renderer: kinetic word captions, hook headline, moving waveform, progress bar.

ADR 0002 (docs/adr/0002-reel-renderer.md), spec docs/design/reel/spec.md. Output is a 1080x1920,
30 fps H.264/AAC mp4. Pillow draws one RGBA PNG per visual state (a new state at every word
boundary and at hook/end-card changes); ffmpeg reads them through an ffconcat list and overlays
them on the background, `showwaves` and the progress bar it draws itself.

The first half of this file is pure standard-library logic (clip.json parsing, caption tokens,
line breaking, the timeline). Pillow and ffmpeg are used only from `render` down.
"""
import difflib
import json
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
LOG = []


def log(msg):
    LOG.append(msg)
    print(f"reel: {msg}")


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
            "hook": short_title(title) if title else "", "topic": "", "captions": []}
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
        spec["hook"] = data["hook"].strip()
    elif "hook" in data:
        log("clip.json hook invalid; episode title used")
    try:
        from seo import fix_text as fix
    except ImportError:  # tools/ not importable: compare against the raw text
        def fix(t):
            return t
    spec["captions"] = valid_captions(data.get("captions"), spec, segments, fix)
    return spec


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


def timeline(units, pages, dur):
    """[(start, duration, state)]: a new entry only where the visual state changes."""
    marks = {0.0, dur, HOOK_END, dur - END_CARD}
    for p in pages:
        marks.update((p["start"], p["end"]))
    marks.update(u[0] for u in units)
    ts = sorted(m for m in marks if 0.0 <= m <= dur)
    ts = [t for t in ts if t == 0.0 or t >= FIRST_HOLD]
    out = []
    for a, b in zip(ts, ts[1:]):
        if b - a < 1e-6:
            continue
        st = state_at(a + 1e-6, units, pages, dur)
        if out and out[-1][2] == st:
            out[-1] = (out[-1][0], out[-1][1] + (b - a), st)
        else:
            out.append((a, b - a, st))
    return out


def keywords(text_sources):
    """Words worth emphasis: those named in the hook/topic (5+ letters); digits are added per word."""
    return {norm(w) for s in text_sources for w in s.split() if len(norm(w)) >= 5}


# ---------- drawing ----------

FONT_FILES = {
    "black": ["Inter-Black", "Inter-ExtraBold", "Inter-Bold"],
    "regular": ["Inter-Medium", "Inter-Regular"],
}
FONT_DIRS = ["/usr/share/fonts/truetype/inter", "/usr/share/fonts/opentype/inter"]
FONT_LAST = {"black": ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"],
             "regular": ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf"]}


def caption_pages(units):
    """Caption pages broken by measured width at the fixed caption size."""
    from PIL import ImageFont
    f = ImageFont.truetype(font_path("black"), CAP_PX)
    return make_pages(units, f.getlength)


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


def ffconcat(tl, paths):
    lines = ["ffconcat version 1.0"]
    for (_t, dur, _st), p in zip(tl, paths):
        lines += [f"file '{Path(p).as_posix()}'", f"duration {dur:.6f}"]
    lines.append(f"file '{Path(paths[-1]).as_posix()}'")  # concat demuxer drops the last duration
    return "\n".join(lines) + "\n"


def render(ep, audio, spec, segments, words_doc, out, workdir, fix=lambda t: t):
    """Render option A to `out`. Raises on any failure (the caller degrades)."""
    start, dur = float(spec["start"]), float(spec["duration"])
    units = build_units(segments, words_doc, start, dur, fix, spec.get("captions", []))
    pages = caption_pages(units)
    if not units:
        log("no captions in the window; hook, waveform and end card only")
    tl = timeline(units, pages, dur)
    painter = Painter(units, pages, spec, ep, dur)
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
        f"[a1]showwaves=s={SAFE_R - SAFE_L}x220:mode=cline:colors=0x{acc}@0.9:rate={FPS}:scale=sqrt:draw=full,format=rgba[wave];"
        f"[bg][wave]overlay={SAFE_L}:850:shortest=1[b1];"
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
    units = build_units(segments, words_doc, float(spec["start"]), dur, fix, spec.get("captions", []))
    pages = caption_pages(units)
    painter = Painter(units, pages, spec, ep, dur)
    tmp = Path(out).with_suffix(".tmp.png")
    painter.draw(state_at(t, units, pages, dur), tmp)
    base = Image.new("RGBA", (W, H), BG)
    base.alpha_composite(Image.open(tmp))
    base.convert("RGB").save(out)
    tmp.unlink()
