import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import transcribe  # noqa: E402

SEGS = [{"start": 0.0, "end": 2.5, "text": "Merhaba dünya."},
        {"start": 3.1, "end": 5.0, "text": "İkinci cümle."}]
WORDS = [[[0.0, 1.0, "Merhaba"], [1.1, 2.5, "dünya."]],
         [[3.1, 4.0, "İkinci"], [4.1, 5.0, "cümle."]]]


class WordsJson(unittest.TestCase):
    def test_one_entry_per_segment_with_start(self):
        d = json.loads(transcribe.words_json("2026-12-01", SEGS, WORDS))
        self.assertEqual(d["date"], "2026-12-01")
        self.assertEqual([s["start"] for s in d["segments"]], [0.0, 3.1])
        self.assertEqual(d["segments"][1]["words"][0], [3.1, 4.0, "İkinci"])

    def test_compact_one_segment_per_line(self):
        raw = transcribe.words_json("2026-12-01", SEGS, WORDS)
        self.assertEqual(len(raw.splitlines()), len(SEGS) + 2)
        self.assertNotIn(", ", raw)
        self.assertIn("İkinci", raw)  # not ASCII-escaped

    def test_write_outputs_keeps_transcript_shape_and_writes_words(self):
        info = SimpleNamespace(language="tr", duration=5.0)
        with tempfile.TemporaryDirectory() as tmp:
            transcribe.ROOT = Path(tmp)
            transcribe.write_outputs("2026-12-01", SEGS, info, WORDS)
            ep = Path(tmp) / "episodes" / "2026-12-01"
            t = json.loads((ep / "transcript.json").read_text(encoding="utf-8"))
            self.assertEqual(set(t), {"date", "language", "duration", "segments"})
            self.assertEqual(t["segments"], SEGS)
            w = json.loads((ep / "words.json").read_text(encoding="utf-8"))
            self.assertEqual(len(w["segments"]), len(t["segments"]))

    def test_no_words_no_file(self):
        info = SimpleNamespace(language="tr", duration=5.0)
        with tempfile.TemporaryDirectory() as tmp:
            transcribe.ROOT = Path(tmp)
            transcribe.write_outputs("2026-12-01", SEGS, info)
            self.assertFalse((Path(tmp) / "episodes" / "2026-12-01" / "words.json").exists())


if __name__ == "__main__":
    unittest.main()
