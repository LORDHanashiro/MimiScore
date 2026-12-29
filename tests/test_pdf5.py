"""Paper regressions with a matched unmarked guitar and masked printed pages."""
from copy import deepcopy
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/mimiscore/scripts"))
from band import notation
from band.model import validate


def first_page(path):
    from pypdf import PdfReader
    from band.pdf_proof import Page

    return Page(PdfReader(path).pages[0], 0)


def span_text(span):
    return "".join(chr(c[0]) for c in span["chars"])


def cover_page(src, dest, rect, dash=None):
    """Mask ink on page one without changing the underlying text or fonts."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject

    book = PdfWriter(clone_from=src)
    page = book.pages[0]

    def fill(box, gray):
        x, y, right, bottom = box
        base = float(page.mediabox.top) - bottom
        return f"{gray} g {x:.5f} {base:.5f} {right-x:.5f} {bottom-y:.5f} re f\n".encode("ascii")

    # Restore default page coordinates before overprinting the converter's artwork.
    overlay = fill(rect, 1)
    if dash is not None:
        overlay += fill(dash, 0)
    stream = DecodedStreamObject()
    stream.set_data(b"q\n" + page.get_contents().get_data() + b"\nQ\nq\n" + overlay + b"Q\n")
    page.replace_contents(stream)
    book.write(dest)


def exercise():
    tracks = [dict(id=name, kind="guitar", name="Guitar", program=25, tuning=[40, 45, 50, 55, 59, 64])
              for name in ("marked", "plain")]
    events = []
    for tr in tracks:
        for i, fret in enumerate([9, 12, 9]):
            events.append(dict(track=tr["id"], id=tr["id"]+str(i), source="exercise",
                               t=3360+i*480, d=480, n=64+fret, string=1, fret=fret, v=80, gate=.9,
                               legatoToNext=tr["id"] == "marked" and i < 2))
    doc = dict(schema="bt/1", title="H P", artist="Study", edition="1", transcriber="QA",
               ppq=960, offset=0, key=0, tracks=tracks, events=events,
               bars=[dict(num=4, den=4, bpm=96, ticks=3840) for _ in range(3)],
               layout={t["id"]: dict(lineAfter=[1], pageAfter=[2]) for t in tracks})
    validate(doc)
    return doc


class PrintSource(unittest.TestCase):
    def test_turns_before_tail_density(self):
        doc = exercise()
        doc["bars"] *= 2

        def cost(pages, blocked):
            elements = [ET.Element("m", page=str(p), y=str(i//2)) for i, p in enumerate(pages)]
            def gap(i):
                return dict(rest_s=0 if i == blocked else 1, held=False)
            return notation._cost(pages, elements, gap, doc, {}, set())

        balanced, sparse = [1, 1, 2, 2, 2, 2], [1, 1, 1, 1, 2, 2]
        self.assertLess(cost(balanced, None), cost(sparse, None))
        self.assertLess(cost(sparse, 2), cost(balanced, 2))

    def test_transient_tab_text_at_original_beats(self):
        doc = exercise()
        original = deepcopy(doc)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "ensemble.musicxml"
            notation.write_xml(doc, path, doc["tracks"], 6)
            before = path.read_bytes()
            stats = notation.verify_xml(doc, path)
            src, marks = notation._print_source(doc, doc["tracks"], path, Path(tmp), stats)
            self.assertEqual([(m["text"], m["tick"]) for m in marks], [("H", 3360), ("P", 3840)])
            labels = [d for d in ET.parse(src).findall(".//direction") if d.findtext("staff") == "2"]
            self.assertEqual([(d.findtext("direction-type/words"), d.findtext("offset"))
                              for d in labels], [("H", "3360"), ("P", "0")])
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(doc, original)


@unittest.skipUnless(os.environ.get("BT_MUSESCORE"), "requires the supported MuseScore converter")
class PrintedPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.path = Path(tmp.name)
        proof = notation._proof
        cls.books = {}

        def keep(dest, doc, tr, pages, elements, gap, opt, source, *args):
            # Preserve the pre-publication page for isolated damage tests.
            raw = cls.path / (dest.stem+"-raw.pdf")
            raw.write_bytes(source.read_bytes())
            cls.books[dest.stem] = (dest, doc, tr, pages, elements, gap, opt, raw, *args)
            return proof(*cls.books[dest.stem])

        with patch.object(notation, "_proof", keep):
            cls.reports = notation.produce(exercise(), cls.path)["scores"]

    def test_cross_bar_labels_and_rest_page(self):
        marked, plain = [self.reports[t]["pages"] for t in ("marked", "plain")]
        self.assertEqual([p["systems"] for p in marked], [2, 1])
        self.assertEqual(marked[1]["bars"], [3, 3])
        self.assertEqual(marked[1]["staves_checked"], 2)
        self.assertNotEqual(marked[0]["screen_sha256"], plain[0]["screen_sha256"])
        self.assertEqual(marked[1]["screen_sha256"], plain[1]["screen_sha256"])
        self.assertFalse(plain[0]["visible_legato"])
        for name in ("full", "marked"):
            score = self.reports[name]
            self.assertEqual(score["legato"], dict(xml_pairs=2, native_labels=2, visible_actions=2))
            self.assertEqual([(m["bar"], m["text"]) for p in score["pages"] for m in p["visible_legato"]],
                             [(1, "H"), (2, "P")])

    def test_reject_masked_pages_and_hidden_characters(self):
        label = self.reports["marked"]["pages"][0]["visible_legato"][0]
        second = self.books["plain"][4][1]
        y, height = (float(second.get(key))/200 for key in ("y", "sy"))
        for case, name, rect, error in [
            ("blank", "plain", (0, 0, 595, 842), "无内容"),
            ("no_title", "plain", (0, 26, 595, 62), "标题"),
            ("no_number", "plain", (0, 797, 595, 831), "页码"),
            ("title_only", "full", (0, 96, 595, 795), "正文谱线"),
            ("second_system", "plain", (0, y-10, 595, y+height+10), "正文谱线"),
            ("letter", "marked", label["bbox_pt"], "击勾弦"),
        ]:
            with self.subTest(case=case):
                original, *args = self.books[name]
                damaged = self.path / (case+".pdf")
                cover_page(original, damaged, rect)
                with self.assertRaisesRegex(ValueError, error):
                    notation._proof(damaged, *args)

    def test_publication_metadata_and_multilingual_text(self):
        from pypdf import PdfReader
        _, doc, tr, pages, _, _, _, raw, *_ = self.books["plain"]
        doc = dict(doc, title="试奏 (A) / テスト", transcriber="乐手", edition="修订版")
        dest = self.path / "unicode.pdf"
        notation._publish(raw, dest, doc, tr, pages)
        reader = PdfReader(dest)
        self.assertEqual(reader.metadata.title, doc["title"])
        self.assertEqual(reader.metadata.author, doc["transcriber"])
        self.assertEqual(reader.metadata.subject, doc["edition"])
        labels = [b["label"] for b in doc["bars"] if b.get("label")]
        self.assertEqual([item.title for item in reader.outline], labels or [doc["title"]])
        text = reader.pages[0].extract_text()
        for label in (doc["title"], doc["edition"], doc["transcriber"]):
            self.assertIn(label, text)
        with self.assertRaisesRegex(ValueError, "U\\+10FFFF"):
            notation._publish(raw, self.path / "missing.pdf",
                              dict(doc, title=chr(0x10FFFF)), tr, pages)

    def test_reject_incomplete_book_and_small_erasures(self):
        from pypdf import PdfWriter

        original, *args = self.books["plain"]
        book = PdfWriter(clone_from=original)
        del book.pages[1]
        book.write(self.path / "short.pdf")
        with self.assertRaisesRegex(ValueError, "实页数"):
            notation._proof(self.path / "short.pdf", *args)
        fret = next(s for s in first_page(original).get_texttrace()
                    if s["font"] == "FreeSans" and span_text(s).isdecimal())
        cover_page(original, self.path / "fret.pdf", fret["bbox"])
        with self.assertRaisesRegex(ValueError, "渲染不符"):
            notation._proof(self.path / "fret.pdf", *args)


if __name__ == "__main__":
    unittest.main()
