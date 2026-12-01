import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import reel  # noqa: E402
import social  # noqa: E402

SEGS = [{"start": 10.0, "end": 14.0, "text": "Antropic bugün yeni modeli duyurdu."},
        {"start": 14.5, "end": 18.0, "text": "O deyi devlete test yetkisi istiyor."},
        {"start": 90.0, "end": 95.0, "text": "Bu segment pencerenin dışında."}]
WORDS = {"segments": [
    {"start": 10.0, "words": [[10.0, 10.8, "Antropic"], [10.9, 11.5, "bugün"], [11.6, 12.2, "yeni"],
                              [12.3, 13.0, "modeli"], [13.1, 14.0, "duyurdu."]]},
    {"start": 14.5, "words": [[14.5, 15.0, "O"], [15.0, 15.4, "deyi"], [15.5, 16.0, "devlete"], [16.1, 16.5, "test"],
                              [16.6, 17.2, "yetkisi"], [17.3, 18.0, "istiyor."]]},
    {"start": 90.0, "words": [[90.0, 95.0, "x"]]}]}


def fix(t):
    return t.replace("Antropic", "Anthropic").replace("O deyi", "Amodei")


class ParseClip(unittest.TestCase):
    def setUp(self):
        reel.LOG.clear()

    def test_missing_file_defaults(self):
        s = reel.parse_clip(None, "Kısa başlık")
        self.assertEqual((s["start"], s["duration"], s["hook"]), (30.0, 60.0, "Kısa başlık"))

    def test_not_an_object_or_bad_json_defaults(self):
        for raw in ("[1]", "{oops", '"x"'):
            self.assertEqual(reel.parse_clip(raw, "T")["duration"], 60.0)

    def test_duration_clamped_and_start_clamped_to_episode(self):
        s = reel.parse_clip('{"start": 5000, "duration": 10}', "T", episode_duration=600)
        self.assertEqual((s["duration"], s["start"]), (45.0, 555.0))
        self.assertEqual(reel.parse_clip('{"duration": 99}', "T")["duration"], 60.0)

    def test_each_field_falls_back_alone(self):
        s = reel.parse_clip('{"start": "x", "duration": 50, "hook": 7, "topic": "Konu"}', "Başlık")
        self.assertEqual((s["start"], s["duration"], s["hook"], s["topic"]), (30.0, 50.0, "Başlık", "Konu"))
        self.assertTrue(reel.LOG)

    def test_long_title_shortened_to_32(self):
        self.assertLessEqual(len(reel.parse_clip(None, "çok " * 40)["hook"]), 32)


class Captions(unittest.TestCase):
    SPEC = {"start": 8.0, "duration": 60.0}

    def setUp(self):
        reel.LOG.clear()

    def test_snap(self):
        self.assertEqual(reel.snap(14.3, [10.0, 14.5]), 14.5)
        self.assertIsNone(reel.snap(12.0, [10.0, 14.5]))

    def test_override_accepted_and_snapped(self):
        c = reel.valid_captions([{"at": 14.4, "text": "Amodei devlete test yetkisi istiyor."}], self.SPEC, SEGS, fix)
        self.assertEqual(c, [{"at": 14.5, "text": "Amodei devlete test yetkisi istiyor."}])

    def test_override_rewrite_rejected(self):
        c = reel.valid_captions([{"at": 14.5, "text": "Tamamen başka bir cümle yazıldı burada"}], self.SPEC, SEGS, fix)
        self.assertEqual(c, [])
        self.assertTrue(reel.LOG)

    def test_override_outside_window_or_off_segment_rejected(self):
        self.assertEqual(reel.valid_captions([{"at": 90.0, "text": "Bu segment pencerenin dışında."}],
                                             self.SPEC, SEGS), [])
        self.assertEqual(reel.valid_captions([{"at": 50.0, "text": "x"}, "junk", {"at": 14.5}], self.SPEC, SEGS), [])

    def test_map_words_keeps_timing_and_corrects_text(self):
        u = reel.map_words(WORDS["segments"][1]["words"], "Amodei devlete test yetkisi istiyor.")
        self.assertEqual([x[2] for x in u], ["Amodei", "devlete", "test", "yetkisi", "istiyor."])
        self.assertAlmostEqual(u[0][0], 14.5)
        self.assertAlmostEqual(u[0][1], 15.4)       # takes the span of "O deyi"
        self.assertEqual(tuple(u[2][:2]), (16.1, 16.5))

    def test_map_words_split_in_proportion(self):
        u = reel.map_words([[0.0, 1.0, "ab"]], "ab cd")
        self.assertAlmostEqual(u[0][1], 0.5)
        self.assertAlmostEqual(u[1][1], 1.0)

    def test_build_units_uses_words_and_clip_relative_time(self):
        units = reel.build_units(SEGS, WORDS, 8.0, 60.0, fix)
        self.assertEqual(units[0][2], "Anthropic")
        self.assertAlmostEqual(units[0][0], 2.0)
        self.assertAlmostEqual(units[0][1], 2.8)
        self.assertEqual(len(units), 5 + 5)           # the third segment is outside the window

    def test_missing_or_mismatched_words_give_phrase_chunks(self):
        for doc in (None, {"segments": [{"start": 99.0, "words": [[0, 1, "x"]]}]}):
            units = reel.build_units(SEGS[:1], doc, 8.0, 60.0, fix)
            self.assertTrue(all(len(u[2].split()) in (2, 3) for u in units))
            self.assertEqual(" ".join(u[2] for u in units), "Anthropic bugün yeni modeli duyurdu.")
            self.assertAlmostEqual(units[0][0], 2.0)
            self.assertAlmostEqual(units[-1][1], 6.0)

    def test_phrase_chunks_sizes(self):
        for n in range(2, 12):
            sizes = [len(c[2].split()) for c in reel.phrase_chunks(" ".join(["ab"] * n), 0, 7)]
            self.assertEqual(sum(sizes), n)
            self.assertTrue(all(s in (2, 3) for s in sizes), (n, sizes))


class Layout(unittest.TestCase):
    @staticmethod
    def units():
        words = ("Anthropic yeni modelinin ön eğitimini en az altı hafta erteledi çünkü güvenlik testleri "
                 "beklenenden uzun sürdü ve devlet yetkilileri bunu yakından izliyor").split()
        return [(i * 0.5, i * 0.5 + 0.45, w) for i, w in enumerate(words)]

    def test_pages_two_lines_of_24(self):
        u = self.units()
        pages = reel.make_pages(u)
        for p in pages:
            self.assertLessEqual(len(p["lines"]), 2)
            for ln in p["lines"]:
                self.assertLessEqual(len(" ".join(u[i][2] for i in ln)), 24)
        self.assertEqual([i for p in pages for ln in p["lines"] for i in ln], list(range(len(u))))

    def test_pages_shown_at_least_0_7_s_and_first_from_frame_0(self):
        pages = reel.make_pages(self.units())
        self.assertEqual(pages[0]["start"], 0.0)
        for p in pages:
            self.assertGreaterEqual(p["end"] - p["start"], 0.7 - 1e-9)

    def test_timeline_is_contiguous_and_frame0_holds(self):
        u = self.units()
        tl = reel.timeline(u, reel.make_pages(u), 60.0)
        self.assertEqual(tl[0][0], 0.0)
        self.assertGreaterEqual(tl[0][1], reel.FIRST_HOLD)
        for (a, d, _s), (b, _d2, _s2) in zip(tl, tl[1:]):
            self.assertAlmostEqual(a + d, b, places=5)
        self.assertAlmostEqual(tl[-1][0] + tl[-1][1], 60.0, places=5)
        states = [s for _t, _d, s in tl]
        self.assertTrue(states[0][0] and not states[-1][0])        # hook first, not last
        self.assertTrue(states[-1][1] and not states[0][1])        # end card last

    def test_timeline_without_captions(self):
        tl = reel.timeline([], [], 60.0)
        self.assertEqual([s[2][:2] for s in tl], [(True, False), (False, False), (False, True)])

    def test_tr_upper(self):
        self.assertEqual(reel.tr_upper("istanbul ışık"), "İSTANBUL IŞIK")

    def test_keywords(self):
        self.assertIn("anthropic", reel.keywords(["Anthropic frene bastı"]))


def _have_pillow():
    try:
        import PIL  # noqa: F401
    except ImportError:
        return False
    return True


@unittest.skipUnless(_have_pillow(), "needs Pillow")
class SafeZone(unittest.TestCase):
    """Spec 8: content inside the safe box x 60-940; captions >= 64 px and fitted by width."""

    WORDS = ("Anthropic yeni modelinin ön eğitimini düzenleyicilerin değerlendirmelerini "
             "büyük ölçüde yavaşlatabileceğini açıkladı çünkü güvenlik testleri "
             "WWWWWWWWWWWW MMMMMMMMMM beklenenden çok uzun sürdü").split()

    def units(self):
        return [(i * 0.5, i * 0.5 + 0.45, w) for i, w in enumerate(self.WORDS)]

    def painter(self):
        u = self.units()
        pages = reel.caption_pages(u)
        ep = {"title": "Test bölümü", "date": "2026-12-01"}
        spec = {"hook": "Yapay zekâ düzenleyicilerle karşı karşıya", "topic": "Güvenlik testleri"}
        return reel.Painter(u, pages, spec, ep, 60.0), pages

    def test_safe_box_constants(self):
        self.assertEqual((reel.SAFE_L, reel.SAFE_R, reel.CX), (60, 940, 500))

    def test_every_state_stays_inside_safe_box(self):
        painter, pages = self.painter()
        states = [(True, False, 0, 0), (False, False, 0, 1), (False, True, None, None),
                  (False, False, len(pages) - 1, len(self.WORDS) - 1)]
        states += [(False, False, k, None) for k in range(len(pages))]
        with tempfile.TemporaryDirectory() as tmp:
            from PIL import Image
            for n, st in enumerate(states):
                out = Path(tmp) / f"{n}.png"
                painter.draw(st, out)
                box = Image.open(out).getchannel("A").getbbox()
                self.assertIsNotNone(box)
                self.assertGreaterEqual(box[0], 60, st)
                self.assertLessEqual(box[2], 940, st)

    def test_captions_are_64px_and_fit_the_column(self):
        painter, pages = self.painter()
        self.assertEqual(painter.cap_size, 64)
        self.assertGreaterEqual(painter.cap.size, 64)
        for p in pages:
            self.assertLessEqual(len(p["lines"]), 2)
            for ln in p["lines"]:
                text = " ".join(self.WORDS[i] for i in ln)
                if len(ln) > 1:
                    self.assertLessEqual(painter.cap.getlength(text), reel.CAP_MAX_W, text)

    def test_waveform_and_progress_bar_span_safe_box(self):
        cmds = []
        with mock.patch.object(reel.subprocess, "run", lambda c, **k: cmds.append(c)),                 tempfile.TemporaryDirectory() as tmp:
            reel.render({"title": "T", "date": "2026-12-01"}, "a.mp3", {"start": 0, "duration": 10},
                        [], {}, Path(tmp) / "o.mp4", tmp)
        chain = cmds[0][cmds[0].index("-filter_complex") + 1]
        self.assertIn("overlay=60:850", chain)
        self.assertIn("overlay=60:1452", chain)
        self.assertNotIn("overlay=100:", chain)


class Ladder(unittest.TestCase):
    EP = {"date": "1999-01-01", "title": "T", "summary": "S"}

    def run_ladder(self, renderers, legacy):
        with mock.patch.object(social, "legacy_audiogram", legacy), mock.patch.object(social, "segments", lambda *a: []):
            return social.render_clip(self.EP, "a.mp3", {"start": 0, "duration": 50}, "o.mp4", "w", renderers)

    def test_reel_ok_skips_legacy(self):
        legacy = mock.Mock()
        self.assertEqual(self.run_ladder([("A", mock.Mock())], legacy), "A")
        legacy.assert_not_called()

    def test_reel_failure_degrades_to_legacy(self):
        legacy = mock.Mock()
        self.assertEqual(self.run_ladder([("A", mock.Mock(side_effect=RuntimeError("boom")))], legacy), "legacy")
        legacy.assert_called_once()

    def test_first_failing_renderer_degrades_to_next(self):
        legacy, a = mock.Mock(), mock.Mock()
        r = [("B", mock.Mock(side_effect=ValueError)), ("A", a)]
        self.assertEqual(self.run_ladder(r, legacy), "A")
        a.assert_called_once()
        legacy.assert_not_called()

    def test_default_ladder_uses_reel_render(self):
        with mock.patch.object(reel, "render") as r, mock.patch.object(social, "legacy_audiogram") as legacy:
            self.assertEqual(social.render_clip(self.EP, "a.mp3", {"start": 0, "duration": 50}, "o", "w"), "A")
        r.assert_called_once()
        legacy.assert_not_called()

    def test_legacy_failure_raises_and_main_exits_nonzero(self):
        with self.assertRaises(RuntimeError):
            self.run_ladder([("A", mock.Mock(side_effect=RuntimeError))], mock.Mock(side_effect=RuntimeError("x")))
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(social, "render_clip", side_effect=RuntimeError("x")), \
                mock.patch.object(social, "load_episode", return_value=self.EP), \
                mock.patch.object(social, "clip_spec", return_value={"start": 0, "duration": 50}), \
                mock.patch.object(social, "segments", return_value=[]), \
                mock.patch.object(sys, "argv", ["social", "--date", "1999-01-01", "--audio", __file__, "--out", tmp]):
            with self.assertRaises(SystemExit) as cm:
                social.main()
            self.assertEqual(cm.exception.code, 1)

    def test_clip_flag_reads_other_file_and_bad_file_is_not_fatal(self):
        ep = {"date": "1999-01-01", "title": "Başlık", "summary": "Özet"}
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "c.json"
            p.write_text('{"start": 12, "hook": "Kanca"}', encoding="utf-8")
            s = social.clip_spec("1999-01-01", ep, p)
            self.assertEqual((s["start"], s["hook"], s["quote"]), (12.0, "Kanca", "Özet"))
            p.write_text("{broken", encoding="utf-8")
            self.assertEqual(social.clip_spec("1999-01-01", ep, p)["start"], 30.0)


def _have_render_tools():
    try:
        import PIL  # noqa: F401
    except ImportError:
        return False
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


@unittest.skipUnless(_have_render_tools(), "needs Pillow and ffmpeg")
class RenderSmoke(unittest.TestCase):
    def test_renders_1080x1920_30fps_with_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            audio = tmp / "a.wav"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=220:d=20", str(audio)],
                           check=True)
            out = tmp / "o.mp4"
            ep = {"date": "2026-12-01", "title": "Deneme bölümü", "summary": "x"}
            spec = {"start": 0.0, "duration": 12.0, "hook": "Kanca metni", "topic": "Konu", "captions": []}
            reel.render(ep, audio, spec, SEGS, WORDS, out, tmp / "w", fix)
            r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "stream=width,height,r_frame_rate,duration", "-of", "json", str(out)],
                               capture_output=True, text=True, check=True)
            st = json.loads(r.stdout)["streams"][0]
            self.assertEqual((st["width"], st["height"], st["r_frame_rate"]), (1080, 1920, "30/1"))
            self.assertAlmostEqual(float(st["duration"]), 12.0, delta=0.1)


BSEGS = [{"start": 100.0 + 3 * i, "end": 102.8 + 3 * i, "text": f"Cümle {i} burada."} for i in range(30)]
BSPEC = {"start": 100.0, "duration": 60.0}


def beat(at, **kw):
    return {"at": at, "kind": "number", "value": "6 hafta", "label": "Ön eğitim ertelendi", "icon": "pause", **kw}


def parse_beats(beats, **extra):
    raw = json.dumps({**BSPEC, "hook": "Kanca", "topic": "Konu", "beats": beats, **extra})
    return reel.parse_clip(raw, "Başlık", 600.0, BSEGS)


class Beats(unittest.TestCase):
    def test_at_is_episode_time_and_snaps_to_a_segment_start(self):
        spec = parse_beats([beat(115.2), beat(136.0)])
        self.assertEqual([(b["at"], b["t"]) for b in spec["beats"]], [(115.0, 15.0), (136.0, 36.0)])
        self.assertTrue(reel.wants_b(spec))

    def test_invalid_beats_are_dropped_not_fatal(self):
        bad = [beat(115.0, kind="gif"), beat(118.0, value=" "), beat(121.0, label=5), beat(7.0),
               beat(100.9), "x", beat(124.0), beat(130.0), dict(beat(110.9), at="a")]
        spec = parse_beats(bad)
        self.assertEqual([b["at"] for b in spec["beats"]], [124.0, 130.0])

    def test_beat_before_the_clip_or_too_late_is_dropped(self):
        spec = parse_beats([beat(99.0), beat(103.0), beat(151.0), beat(157.0)])
        self.assertEqual([b["at"] for b in spec["beats"]], [103.0, 151.0])   # 151 + 3.5 <= 160 - 3

    def test_beats_are_at_least_6_s_apart_and_at_most_4(self):
        spec = parse_beats([beat(106.0), beat(109.0), beat(112.0), beat(118.0), beat(124.0), beat(130.0),
                            beat(136.0)])
        self.assertEqual([b["at"] for b in spec["beats"]], [106.0, 112.0, 118.0, 124.0])

    def test_unknown_icon_keeps_the_beat_without_an_icon(self):
        spec = parse_beats([beat(106.0, icon="openai-logo"), beat(115.0, icon="chip")])
        self.assertEqual([b["icon"] for b in spec["beats"]], [None, "chip"])

    def test_fewer_than_two_valid_beats_or_no_hook_and_topic_means_A(self):
        self.assertFalse(reel.wants_b(parse_beats([beat(106.0)])))
        self.assertFalse(reel.wants_b(parse_beats([])))
        two = [beat(106.0), beat(115.0)]
        self.assertFalse(reel.wants_b(reel.parse_clip(json.dumps({**BSPEC, "beats": two}), "Başlık", 600.0, BSEGS)))
        self.assertTrue(reel.wants_b(reel.parse_clip(json.dumps({**BSPEC, "topic": "Konu", "beats": two}),
                                                     "Başlık", 600.0, BSEGS)))
        self.assertFalse(reel.wants_b({}))

    def test_beats_field_not_a_list_is_ignored(self):
        self.assertEqual(parse_beats("x")["beats"], [])
        self.assertEqual(reel.parse_clip(None, "T")["beats"], [])


class BTimeline(unittest.TestCase):
    BEATS = [{"t": 10.0}, {"t": 30.0}, {"t": 45.0}]

    def setUp(self):
        self.plan = reel.beat_plan(self.BEATS, 60.0)
        self.units = [(i * 0.5, i * 0.5 + 0.45, "söz") for i in range(110)]
        self.pages = reel.make_pages(self.units)

    def state(self, t):
        return reel.state_b(t, self.units, self.pages, 60.0, self.plan)

    def test_plan_windows(self):
        self.assertEqual(self.plan["topic"], (2.5, 6.0))
        self.assertEqual(self.plan["beats"], [(0, 10.0, 13.5), (1, 30.0, 33.5), (2, 45.0, 48.5)])
        self.assertIsNone(reel.beat_plan([{"t": 3.0}], 60.0)["topic"])   # under 0.8 s left for it
        self.assertEqual(reel.beat_plan([{"t": 4.0}], 60.0)["topic"], (2.5, 4.0))
        self.assertEqual(reel.beat_plan([{"t": 1.0}], 60.0)["beats"], [(0, 2.5, 4.5)])  # held until the hook ends

    def test_phases(self):
        self.assertEqual([self.state(t)[0] for t in (0.0, 2.6, 7.0, 11.0, 20.0, 57.5)],
                         ["hook", "topic", "line", "beat", "line", "end"])
        self.assertEqual(self.state(11.0)[1], 0)
        self.assertEqual(self.state(31.0)[1], 1)

    def test_card_motion_is_8_frames_in_and_6_frames_out(self):
        def a(t):
            return reel.card_anim(t, 10.0, 13.5)
        self.assertEqual(a(10.0), ("in", 0))
        self.assertEqual(a(10.0 + 7 / 30), ("in", 7))
        self.assertIsNone(a(10.0 + 8 / 30))
        self.assertIsNone(a(12.0))
        self.assertEqual(a(13.5 - 6 / 30), ("out", 0))
        self.assertEqual(a(13.49), ("out", 5))
        self.assertIsNone(reel.card_anim(0.0, 0.0, 2.5, pop=False))   # frame 0 is fully composed
        self.assertEqual(reel.card_anim(2.4, 0.0, 2.5, pop=False)[0], "out")

    def test_timeline_changes_exactly_at_card_frames(self):
        tl = reel.timeline(self.units, self.pages, 60.0, self.state, reel.plan_marks(self.plan))
        self.assertAlmostEqual(sum(d for _t, d, _s in tl), 60.0, places=3)
        for (t0, d0, _s), (t1, _d, _s2) in zip(tl, tl[1:]):
            self.assertAlmostEqual(t0 + d0, t1, places=3)
        starts = [round(t, 3) for t, _d, s in tl if s[0] == "beat"]
        self.assertIn(10.0, starts)
        self.assertIn(round(10.0 + 8 / 30, 3), starts)          # pop-in is over: a new state
        self.assertEqual([s[2] for t, _d, s in tl if s[0] == "beat" and 10 <= t < 10.3][:2], [("in", 0), ("in", 1)])
        self.assertEqual(tl[0][0], 0.0)
        self.assertGreaterEqual(tl[0][1], reel.FIRST_HOLD)       # frame 0 holds


class Icons(unittest.TestCase):
    def test_the_12_icon_files_match_the_spec_keys(self):
        self.assertEqual(len(reel.ICON_KEYS), 12)
        self.assertEqual(sorted(reel.ICON_KEYS), sorted(p.stem for p in reel.ICON_DIR.glob("*.png")))

    @unittest.skipUnless(_have_pillow(), "needs Pillow")
    def test_icons_are_square_alpha_masks(self):
        from PIL import Image
        for k in reel.ICON_KEYS:
            im = Image.open(reel.ICON_DIR / f"{k}.png")
            self.assertEqual(im.mode, "RGBA", k)
            self.assertEqual(im.size[0], im.size[1], k)
            self.assertIsNotNone(im.getchannel("A").getbbox(), k)
            self.assertEqual(im.getchannel("A").getpixel((0, 0)), 0, k)


class SplitWide(unittest.TestCase):
    def test_wide_phrase_chunk_is_split_into_words_sharing_its_time(self):
        out = reel.split_wide([(0.0, 3.0, "bir ikiiii"), (3.0, 4.0, "tek")], lambda t: 900 if " " in t else 10)
        self.assertEqual([u[2] for u in out], ["bir", "ikiiii", "tek"])
        self.assertAlmostEqual(out[0][1], 1.0)
        self.assertEqual((out[1][0], out[1][1]), (out[0][1], 3.0))


@unittest.skipUnless(_have_pillow(), "needs Pillow")
class BSafeZone(unittest.TestCase):
    EP = {"title": "Test bölümü", "date": "2026-12-01"}
    SPEC = {"hook": "Yapay zekâ düzenleyicilerle karşı karşıya", "hook_given": True, "topic": "Güvenlik testleri",
            "beats": [dict(beat(106.0), t=6.0, tag="GÜVENLİK", label="Yeni modeller karantinada bekletilecek",
                           value="60–90 gün"),
                      dict(beat(120.0), t=20.0, kind="term", value="Alignment", label="", icon="shield"),
                      dict(beat(130.0), t=30.0, kind="chapter", value="Yeni bir bölüm başlıyor", tag="KONU"),
                      dict(beat(140.0), t=40.0, icon="chart-down", value="−%8")]}

    def painter(self, spec=None):
        words = "Anthropic yeni modelin ön eğitimini erteledi ve güvenlik testleri beklenenden çok uzun sürdü"
        units = [(i * 0.5, i * 0.5 + 0.45, w) for i, w in enumerate(words.split())]
        return reel.PainterB(units, reel.caption_pages(units), spec or self.SPEC, self.EP, 60.0)

    def test_every_phase_stays_inside_the_safe_box(self):
        from PIL import Image
        p = self.painter()
        self.assertEqual(len(p.beats), 4)
        states = [("hook", None, None, 0, 0), ("hook", None, ("out", 2), 0, 1), ("topic", None, ("in", 3), 0, 1),
                  ("line", None, None, 0, None), ("end", None, None, None, None)]
        states += [("beat", i, a, 0, 0) for i in range(4) for a in (None, ("in", 0), ("in", 7), ("out", 5))]
        with tempfile.TemporaryDirectory() as tmp:
            for n, st in enumerate(states):
                out = Path(tmp) / f"{n}.png"
                p.draw(st, out)
                box = Image.open(out).getchannel("A").getbbox()
                self.assertGreaterEqual(box[0], reel.SAFE_L, st)
                self.assertLessEqual(box[2], reel.SAFE_R, st)
                self.assertGreaterEqual(box[1], 220, st)
                self.assertLessEqual(box[3], 1540, st)

    def test_cards_end_above_the_waveform_and_captions(self):
        p = self.painter()
        self.assertLessEqual(reel.CARD_TOP + p.hook_layer.height, reel.WAVE_B[0])
        for b in p.beats:
            self.assertLessEqual(reel.CARD_TOP + b["layer"].height, reel.WAVE_B[0])
        self.assertLessEqual(reel.CARD_TOP + p.end_layer.height, 1170)

    def test_a_beat_whose_value_cannot_fit_one_line_is_dropped(self):
        spec = dict(self.SPEC, beats=[dict(self.SPEC["beats"][0], value="çok uzun bir değer " * 3),
                                      self.SPEC["beats"][1], self.SPEC["beats"][3]])
        self.assertEqual([b["kind"] for b in self.painter(spec).beats], ["term", "number"])

    def test_missing_hook_uses_the_first_beat_as_the_hook(self):
        p = self.painter(dict(self.SPEC, hook="Başlıktan", hook_given=False))
        self.assertIs(p.hook_layer, p.beats[0]["layer"])

    def test_captions_stay_64px(self):
        self.assertGreaterEqual(self.painter().cap.size, 64)


@unittest.skipUnless(_have_render_tools(), "needs Pillow and ffmpeg")
class RenderBSmoke(unittest.TestCase):
    EP = {"date": "2026-12-01", "title": "Deneme bölümü", "summary": "x"}

    def test_b_renders_1080x1920_30fps_with_duration_and_overlay_positions(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            audio = tmp / "a.wav"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=220:d=20", str(audio)],
                           check=True)
            out = tmp / "o.mp4"
            spec = {"start": 0.0, "duration": 12.0, "hook": "Kanca metni", "hook_given": True, "topic": "Konu",
                    "captions": [], "beats": [dict(beat(0), t=3.0, at=3.0), dict(beat(0), t=7.0, at=7.0)]}
            seen = []
            real = subprocess.run

            def spy(cmd, **kw):
                seen.append(cmd)
                return real(cmd, **kw)
            with mock.patch.object(reel.subprocess, "run", spy):
                reel.render_b(self.EP, audio, spec, SEGS, WORDS, out, tmp / "w", fix)
            chain = seen[0][seen[0].index("-filter_complex") + 1]
            self.assertIn("overlay=60:1000", chain)
            self.assertIn("enable='lt(t,9.0)'", chain)
            r = real(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                      "stream=width,height,r_frame_rate,duration", "-of", "json", str(out)],
                     capture_output=True, text=True, check=True)
            st = json.loads(r.stdout)["streams"][0]
            self.assertEqual((st["width"], st["height"], st["r_frame_rate"]), (1080, 1920, "30/1"))
            self.assertAlmostEqual(float(st["duration"]), 12.0, delta=0.1)

    def test_b_raises_nobeats_when_fewer_than_two_beats_fit(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = {"start": 0.0, "duration": 12.0, "hook": "K", "hook_given": True, "captions": [],
                    "beats": [dict(beat(0), t=3.0, at=3.0)]}
            with self.assertRaises(reel.NoBeats):
                reel.render_b(self.EP, "a.wav", spec, SEGS, WORDS, Path(tmp) / "o.mp4", tmp, fix)


class LadderB(unittest.TestCase):
    EP = {"date": "1999-01-01", "title": "T", "summary": "S"}
    SPEC = {"start": 0, "duration": 50, "hook_given": True, "hook": "K", "beats": [{"t": 5.0}, {"t": 15.0}]}

    def run_default(self, b, a, legacy, spec=None):
        with mock.patch.object(reel, "render_b", b), mock.patch.object(reel, "render", a), \
                mock.patch.object(social, "legacy_audiogram", legacy), \
                mock.patch.object(social, "segments", lambda *x: []):
            return social.render_clip(self.EP, "a.mp3", spec or self.SPEC, "o", "w")

    def test_default_ladder_is_B_then_A_then_legacy(self):
        b, a, legacy = mock.Mock(), mock.Mock(), mock.Mock()
        self.assertEqual(self.run_default(b, a, legacy), "B")
        a.assert_not_called()
        b, a = mock.Mock(side_effect=reel.NoBeats("1")), mock.Mock()
        self.assertEqual(self.run_default(b, a, legacy), "A")
        a.assert_called_once()
        legacy.assert_not_called()
        self.assertEqual(self.run_default(mock.Mock(side_effect=ValueError), mock.Mock(side_effect=RuntimeError),
                                          legacy), "legacy")
        legacy.assert_called_once()

    def test_clip_without_two_beats_skips_B(self):
        b, a = mock.Mock(), mock.Mock()
        self.assertEqual(self.run_default(b, a, mock.Mock(), dict(self.SPEC, beats=[{"t": 5.0}])), "A")
        b.assert_not_called()


if __name__ == "__main__":
    unittest.main()
