"""Damage the source page before the compositor makes its comparison copy."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_pdf5 import exercise
from band import notation
from band.model import validate


@unittest.skipUnless(os.environ.get("BT_MUSESCORE"), "requires the supported MuseScore converter")
class PrePublication(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        doc = exercise()
        doc["tracks"] = doc["tracks"][:1]
        doc["events"] = doc["events"][:3]
        doc["layout"].pop("plain")
        for ev, fret in zip(doc["events"], [5, 7, 5]):
            ev.update(n=64+fret, fret=fret)
        validate(doc)
        verify = notation._proof

        def capture(dest, song, tr, pages, elements, gap, opt, source, *args):
            if tr:
                original = cls.folder / "unpublished.pdf"
                original.write_bytes(source.read_bytes())
                cls.args = (song, tr, pages, elements, gap, opt, original, *args)
            return verify(dest, song, tr, pages, elements, gap, opt, source, *args)

        with patch.object(notation, "_proof", capture):
            cls.details = notation.produce(doc, cls.folder)["scores"]["marked"]["pages"]

    def test_anchors_and_all_rest_page(self):
        self.assertEqual([row["tab_ink"]["attacks"] for row in self.details], [3, 0])
        self.assertGreaterEqual(self.details[0]["tab_ink"]["glyphs"], 5)

    def test_source_text_survives_but_ink_does_not(self):
        import pymupdf as pdf
        doc, tr, pages, elements, gap, opt, original, *args = self.args
        for name, char, why in [("number", "7", "TAB 品位"), ("dash", "H", "击勾弦")]:
            with self.subTest(case=name):
                src = self.folder / (name + "-source.pdf")
                dst = self.folder / (name + ".pdf")
                with pdf.open(original) as book:
                    page = book[0]
                    area = next(pdf.Rect(word[:4]) for word in page.get_text("words") if word[4] == char)
                    if char == "7":
                        area.y0 += 1
                    else:
                        area.y1 -= .25
                    page.draw_rect(area, color=None, fill=(1, 1, 1))
                    if char == "H":
                        dash = pdf.Rect(area.x0, area.y0 + 3, area.x1, area.y0 + 4.8)
                        page.draw_rect(dash, color=None, fill=(0, 0, 0))
                    book.save(src)
                notation._publish(src, dst, doc, tr, pages)
                with pdf.open(dst) as book:
                    self.assertIn(char, [word[4] for word in book[0].get_text("words")])
                with self.assertRaisesRegex(ValueError, why):
                    notation._proof(dst, doc, tr, pages, elements, gap, opt, src, *args)


if __name__ == "__main__":
    unittest.main()
