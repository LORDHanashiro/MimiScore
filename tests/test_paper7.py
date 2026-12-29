"""Paper round trips for bend, hold, release, pre-bend and slide-out."""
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
from band.notation_xml import technique, verify_xml, write_xml


def study():
    guitar = dict(id="lead", name="Lead", kind="guitar", program=28, tuning=[40, 45, 50, 55, 59, 64])
    low = dict(id="low", name="Bass", kind="bass", program=33, tuning=[28, 33, 38, 43])
    doc = dict(schema="bt/1", title="Return", artist="Exercise", edition="1", transcriber="QA",
               ppq=960, offset=0, key=0, tracks=[guitar, low], events=[],
               bars=[dict(num=4, den=4, bpm=120, ticks=3840) for _ in range(3)])

    def add(track, name, beat, beats, fret, string=1, **extra):
        doc["events"].append(dict(track=track["id"], id=name, t=beat*960, d=beats*960,
                                  string=string, fret=fret, n=track["tuning"][-string]+fret,
                                  v=84, gate=1, source="exercise", **extra))

    add(guitar, "up", 0, 2, 5, bend=[[0, 0], [.25, 2], [.75, 2], [1, 0]])
    add(guitar, "pre", 2, 2, 5, bend=[[0, 2], [.75, 2], [1, 0]])
    add(guitar, "part", 4, 2, 5, bend=[[0, 0], [.5, 2], [1, 1]], palmMute=True)
    add(guitar, "hold", 6, 2, 7, bend=[[0, 0], [.75, 1], [1, 1]])
    for string in [1, 2, 3]:
        add(guitar, "chord"+str(string), 8, 1, 5, string, staccato=True)
    add(guitar, "plain", 9, 1, 5)
    add(low, "out", 3, 2, 3, 3, slide="up", bend=[[0, 0], [.75, 0], [1, 2]])
    add(low, "repick", 5, 1, 1, 2)
    add(low, "down", 6, 1, 6, 2, slide="down")
    validate(doc)
    return doc


class PaperSeven(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.doc = study()

    def save(self, part=None):
        src = self.out / ((part or "full") + ".musicxml")
        tracks = [tr for tr in self.doc["tracks"] if not part or tr["id"] == part]
        write_xml(self.doc, src, tracks, 6)
        verify_xml(self.doc, src, part)
        return src

    def test_bend_actions(self):
        for name in (None, "lead"):
            tree = ET.parse(self.save(name))
            notes = tree.findall("part[1]/measure/note[pitch]")
            staff = [n for n in notes if n.findtext("staff") == "1"]
            tab = [n for n in notes if n.findtext("staff") == "2"]
            for n, t in zip(staff[:3], tab[:3]):
                self.assertEqual((n.findtext("pitch/step"), n.findtext("pitch/octave")), ("A", "5"))
                self.assertEqual((t.findtext(".//string"), t.findtext(".//fret")), ("1", "5"))
            self.assertEqual([[(float(p.findtext("bend-alter")), p.find("pre-bend") is not None,
                                p.find("release") is not None) for p in n.findall(".//bend")] for n in tab[:4]],
                             [[(2, False, False), (2, False, True)], [(2, True, False), (2, False, True)],
                              [(2, False, False), (1, False, True)], [(1, False, False)]])
            self.assertEqual([n.find(".//staccato") is not None for n in staff[4:]], [True]*3 + [False])
            self.assertTrue(all(n.find("cue") is not None and n.get("dynamics") == "0" for n in tab))

    def test_reject_changed_release_or_extra_actions(self):
        src = self.save()
        for i, case in enumerate(("interval", "pre", "extra", "staccato", "slide")):
            with self.subTest(case=case):
                tree = ET.parse(src)
                if case == "interval":
                    tree.find(".//technical/bend[2]/bend-alter").text = "1"
                elif case == "pre":
                    tree.find(".//technical/bend/pre-bend").tag = "release"
                elif case == "extra":
                    ET.SubElement(tree.find(".//technical/bend"), "pre-bend")
                elif case == "staccato":
                    tree.find(".//staccato").tag = "accent"
                else:
                    tree.find(".//doit").tag = "falloff"
                changed = self.out / f"wrong{i}.musicxml"
                tree.write(changed, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "推弦|accent|doit"):
                    verify_xml(self.doc, changed)

    def test_explicit_target_and_chord_string(self):
        note = self.doc["events"][0]
        note.update(bendTarget=2, bend=[[0, 0], [.25, 2], [.5, 2.4], [1, 1.9]])
        self.doc["events"].append(dict(note, id="still", n=64, string=2))
        del self.doc["events"][-1]["bend"], self.doc["events"][-1]["bendTarget"]
        validate(self.doc)
        src = self.save("lead")
        tree = ET.parse(src)
        self.assertEqual([float(c.text) for c in tree.findall("part/measure[1]//bend-alter")], [2, 2, 2])
        self.assertIn("S1 quick ↑full", [c.text for c in tree.findall(".//words")])
        _, marks = notation._print_source(self.doc, self.doc["tracks"][:1], src, self.out,
                                         verify_xml(self.doc, src, "lead"))
        self.assertEqual(marks[0]["text"], "S1 ↑full@0.5q hold")

    def test_delayed_fast_rise(self):
        self.doc["events"][0]["bend"] = [[0, 0], [.5, 0], [.75, 2], [1, 2]]
        src = self.save("lead")
        self.assertIn("quick ↑full", [c.text for c in ET.parse(src).findall(".//words")])
        _, marks = notation._print_source(self.doc, self.doc["tracks"][:1], src, self.out,
                                         verify_xml(self.doc, src, "lead"))
        self.assertEqual(marks[0]["text"], "1q↑full@1.5q hold")

    def test_slide_out_is_on_last_tied_fragment(self):
        for name in (None, "low"):
            bass = ET.parse(self.save(name)).findall("part")[-1]
            self.assertEqual([len(m.findall(".//doit")) for m in bass.findall("measure")], [0, 1, 0])
            self.assertEqual(len(bass.findall(".//falloff")), 1)
            self.assertFalse(bass.findall(".//bend"))
            self.assertFalse(bass.findall(".//slide"))

    def set_repeated_bends(self):
        self.doc["events"][0]["bend"] = [[0, 0], [.25, 2], [.5, 0], [.75, 2], [1, 2]]
        self.doc["events"][1]["bend"] = [[0, 2], [.33, 0], [.67, 2], [1, 2]]

    def test_repeat_bend_and_prebend_no_repick(self):
        self.set_repeated_bends()
        for name in (None, "lead"):
            tree = ET.parse(self.save(name))
            bar = tree.find("part/measure")
            self.assertEqual(len(bar.findall("note[pitch]")), 4)
            tab = [n for n in bar.findall("note") if n.findtext("staff") == "2"]
            for i, note in enumerate(tab):
                steps = note.findall(".//bend")
                self.assertEqual([float(x.findtext("bend-alter")) for x in steps], [2, 2, 2])
                self.assertEqual([x.find("release") is not None for x in steps], [False, True, False])
                self.assertEqual(steps[0].find("pre-bend") is not None, bool(i))
            tech = tab[1].find(".//technical")
            tech.remove(tech.findall("bend")[1])
            src = self.out / f"missing-{name}.xml"
            tree.write(src, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "推弦段数"):
                verify_xml(self.doc, src, name)
        self.assertEqual(technique(self.doc["events"][0], tab=True), "↑full@0.5q↓@1q↑full@1.5q hold")
        self.assertEqual(technique(self.doc["events"][1], tab=True), "pre full↓@0.66q↑full@1.34q hold")

    def test_speed_ignores_tail_and_release_end_is_visible(self):
        def ramp(q, end):
            curve = [[0, 0], [.16/q, 0], [1.4/q, 2], [2/q, 2], [end/q, 0], [1, 0]]
            return dict(self.doc["events"][0], d=q*960, bend=curve)
        a, b, c = ramp(4, 3), ramp(8, 3), ramp(8, 5)
        self.assertEqual(technique(a), technique(b))
        self.assertEqual(technique(a, tab=True), technique(b, tab=True))
        self.assertTrue(technique(b, tab=True).endswith("↓@3q"))
        self.assertTrue(technique(c, tab=True).endswith("↓@5q"))

    def test_wrap_long_gestures_without_losing_the_turn(self):
        text = "0.44q↑¼@0.79q–0.94q↓@1q"
        self.assertEqual(notation._gesture_lines(text), ["0.44q↑¼@0.79q", "–0.94q↓@1q"])
        for plain in ("sl.↘", "↑full@0.5q hold", "pre full–1.5q↓@2q"):
            self.assertEqual(notation._gesture_lines(plain), [plain])
        many = "↑full@0.25q↓@0.5q↑full@0.75q↓@1q↑full@1.5q hold"
        rows = notation._gesture_lines(many)
        self.assertEqual("".join(rows), many)
        self.assertLessEqual(max(map(len, rows)), 18)

    def add_kit(self):
        self.doc["tracks"].append(dict(id="kit", name="Kit", kind="drums", program=0))
        for i, (vel, extra) in enumerate(((49, {}), (80, {"ghost": True}), (29, {"ghost": False}))):
            self.doc["events"].append(dict(track="kit", source="drums", n=38, v=vel,
                                           t=960*i, d=960, gate=1, id=f"hit{i}", **extra))
        validate(self.doc)

    def test_explicit_ghost_independent_of_velocity(self):
        self.add_kit()
        tree = ET.parse(self.save("kit"))
        heads = tree.findall(".//notehead")
        self.assertEqual([x.get("parentheses") for x in heads], ["no", "yes", "no"])
        heads[0].set("parentheses", "yes")
        src = self.out / "wrong-ghost.xml"
        tree.write(src, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "括号"):
            verify_xml(self.doc, src, "kit")

    @unittest.skipUnless(os.environ.get("BT_MUSESCORE"), "requires the supported MuseScore converter")
    def test_printed_bend_turns_and_ghost_position(self):
        import pymupdf as pdf
        self.doc["bars"] = self.doc["bars"][:1]
        self.doc["tracks"] = self.doc["tracks"][:1]
        self.doc["events"] = self.doc["events"][:2]
        self.set_repeated_bends()
        self.add_kit()
        scores = notation.produce(self.doc, self.out)["scores"]
        for name in ("lead", "full"):
            marks = scores[name]["pages"][0]["visible_bends_slides"]
            self.assertEqual([m["text"] for m in marks],
                             ["↑full@0.5q↓@1q↑full@1.5q hold", "pre full↓@0.66q↑full@1.34q hold"])
        for name in ("kit", "full"):
            # In this one-bar study only the drum notes have filled quarter
            # heads. The sole pair of vector parentheses must enclose hit 2.
            with pdf.open(next(self.out.glob(f"*/{name}.pdf"))) as book:
                page = book[0]
                heads = sorted(c[3][0] for span in page.get_texttrace()
                               for c in span["chars"] if c[0] == 0xe0a4)
                arcs = sorted(item["rect"].x0 for item in page.get_drawings()
                              if [s[0] for s in item["items"]] == ["c", "c"])
                self.assertEqual((len(heads), len(arcs)), (3, 2))
                self.assertTrue(heads[0] < arcs[0] < heads[1] < arcs[1] < heads[2])

    @unittest.skipUnless(os.environ.get("BT_MUSESCORE"), "requires the supported MuseScore converter")
    def test_visible_marks_and_covered_ink(self):
        import pymupdf as pdf
        proof = notation._proof
        saved = []

        def capture(dest, doc, tr, pages, elements, gap, opt, src, *args):
            if dest.stem == "lead":
                raw = self.out / "raw.pdf"
                raw.write_bytes(src.read_bytes())
                saved.extend((doc, tr, pages, elements, gap, opt, raw, *args))
            return proof(dest, doc, tr, pages, elements, gap, opt, src, *args)

        with patch.object(notation, "_proof", capture):
            scores = notation.produce(self.doc, self.out)["scores"]
        guitar = ["↑full@0.5q–1.5q↓@2q", "pre full–1.5q↓@2q", "↑full@1q↓½@2q", "↑½@1.5q hold"]
        bass = ["sl.↗", "sl.↘"]
        for name, want in (("full", guitar + bass), ("lead", guitar), ("low", bass)):
            page = scores[name]["pages"][0]
            self.assertEqual([m["text"] for m in page["visible_bends_slides"]], want)
            self.assertEqual(page["visible_legato"], [])
            if name != "low":
                with pdf.open(next(self.out.glob(f"*/{name}.pdf"))) as book:
                    self.assertIn("pre full rel.", book[0].get_text())
                    self.assertEqual(book[0].get_text().count("\ue4a2"), 1)  # one staccato for the chord
        rect = scores["lead"]["pages"][0]["visible_bends_slides"][1]["bbox_pt"]
        bad = self.out / "covered.pdf"
        with pdf.open(next(self.out.glob("*/lead.pdf"))) as book:
            book[0].draw_rect(rect, color=None, fill=(1, 1, 1))
            book.save(bad)
        with self.assertRaisesRegex(ValueError, "推弦"):
            proof(bad, *saved)


if __name__ == "__main__":
    unittest.main()
