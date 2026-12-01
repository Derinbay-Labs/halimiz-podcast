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


if __name__ == "__main__":
    unittest.main()
