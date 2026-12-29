"""Damage the source page before the compositor makes its comparison copy."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_pdf5 import cover_page, exercise, first_page, span_text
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
        doc, tr, pages, elements, gap, opt, original, *args = self.args
        for name, char, font, why in [("number", "7", "FreeSans", "TAB 品位"),
                                      ("dash", "H", "Italic", "击勾弦")]:
            with self.subTest(case=name):
                src = self.folder / (name + "-source.pdf")
                dst = self.folder / (name + ".pdf")
                x, y, right, bottom = next(s["bbox"] for s in first_page(original).get_texttrace()
                                           if font in s["font"] and span_text(s) == char)
                if char == "7":
                    cover_page(original, src, (x, y + 1, right, bottom))
                else:
                    cover_page(original, src, (x, y, right, bottom - .25),
                               dash=(x, y + 3, right, y + 4.8))
                notation._publish(src, dst, doc, tr, pages)
                # The title also says H. Check the actual TAB label survives.
                self.assertIn(char, [span_text(s) for s in first_page(dst).get_texttrace()
                                     if font in s["font"]])
                with self.assertRaisesRegex(ValueError, why):
                    notation._proof(dst, doc, tr, pages, elements, gap, opt, src, *args)


if __name__ == "__main__":
    unittest.main()
