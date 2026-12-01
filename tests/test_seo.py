import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import seo  # noqa: E402


class Glossary(unittest.TestCase):
    def test_new_rows(self):
        self.assertEqual(seo.fix_text("Antropic açıkladı"), "Anthropic açıkladı")
        self.assertEqual(seo.fix_text("CEO'su o deyi dedi"), "CEO'su Amodei dedi")
        self.assertEqual(seo.fix_text("yeni regulasyon geliyor"), "yeni regülasyon geliyor")
        self.assertEqual(seo.fix_text("regulasyonlar"), "regülasyonlar")
        self.assertEqual(seo.fix_text("Regulasyon geliyor."), "Regülasyon geliyor.")

    def test_existing_rows_still_work(self):
        self.assertEqual(seo.fix_text("Antropik"), "Anthropic")


if __name__ == "__main__":
    unittest.main()
