"""MusicXML export and equivalence tests. Run via unittest discover -s tests."""
from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_xml5 import rhythm, study
from band.notation_xml import verify_xml, write_xml
from band.model import validate


class XmlSix(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def write(self, doc, name):
        validate(doc)
        src = self.out / (name + ".musicxml")
        write_xml(doc, src, doc["tracks"], 6)
        self.assertEqual(verify_xml(doc, src)["events"], len(doc["events"]))
        return src

    def test_group_ends_inside_a_sounding_note_or_rest(self):
        for k, last in enumerate([1360, -1360]):
            doc = rhythm([240, 320, last])
            doc["bars"] = [dict(num=2, den=4, ticks=1920, bpm=90)]
            bar = ET.parse(self.write(doc, str(k))).find("part/measure")
            notes = bar.findall("note")
            self.assertEqual([n.findtext("duration") for n in notes], ["240", "320", "640", "720"])
            self.assertEqual([(i, m.get("type")) for i, n in enumerate(notes)
                              for m in n.findall("notations/tuplet")], [(1, "start"), (2, "stop")])
            self.assertEqual([n.get("type") for n in bar.findall("note/tie")],
                             ["start", "stop"] if last > 0 else [])
            self.assertIsNotNone(notes[-1].find("dot"))

    def test_partial_bar_rest_prints_actual_duration(self):
        from band.fixtures import sample
        doc = sample('B')
        src = self.write(doc,'pickup')
        tree = ET.parse(src)
        silent = tree.findall('./part/measure[@number="0"]/note[rest]')
        self.assertEqual(tree.findtext("part/measure/direction/direction-type/rehearsal"), "弱起 1/8")
        self.assertGreaterEqual(len(silent),6)
        for n in silent:
            self.assertEqual(n.findtext('duration'),'480')
            self.assertEqual(n.findtext('type'),'eighth')
            self.assertIsNone(n.find('rest').get('measure'))
        self.assertTrue(tree.findall('.//rest[@measure="yes"]'))
        silent[0].find('rest').set('measure','yes')
        tree.write(src,encoding='utf-8')
        with self.assertRaises(ValueError):verify_xml(doc,src)

    def test_reject_extra_instructions(self):
        doc = study()
        src = self.write(doc, "fields")
        key = "part[1]/measure[1]/"
        bass = "part[2]/measure[1]/"
        for loc, setting in [
            (key + "note[1]", "@time-only=2"),
            (key + "note[2]/tie", "@time-only=2"),
            (key + "note[1]/lyric", "@print-object=no"),
            (key + "note[1]", "@print-lyric=no"),
            (key + "note[1]/notations", "<fermata/>"),
            (key + "note[1]/notations", "<arpeggiate/>"),
            (key + "note[1]/notations/articulations", "<tenuto/>"),
            (key + "attributes/clef", "<clef-octave-change>1</clef-octave-change>"),
            (bass + "attributes/staff-details", "@print-object=no"),
            ("part-list/score-part[1]/midi-instrument", "<volume>0</volume>"),
            ("part[1]/measure[2]/note[1]/voice", "01"),
        ]:
            with self.subTest(path=loc, edit=setting):
                tree = ET.parse(src)
                obj = tree.find(loc)
                self.assertIsNotNone(obj)
                if setting.startswith("@"):
                    obj.set(*setting[1:].split("="))
                elif setting.startswith("<"):
                    obj.append(ET.fromstring(setting))
                else:
                    obj.text = setting
                changed = self.out / "one.musicxml"
                tree.write(changed, encoding="utf-8")
                with self.assertRaises(ValueError):
                    verify_xml(doc, changed)

    def test_equivalent_divisions_including_backups_and_offsets(self):
        doc = study()
        src = self.write(doc, "division")
        old = verify_xml(doc, src)
        for factor in (1, 2, 3):
            tree = ET.parse(src)
            for bar in tree.findall("part/measure"):
                attr = bar.find("attributes")
                div = attr.find("divisions")
                if div is None:
                    div = ET.Element("divisions")
                    attr.insert(0, div)
                div.text = str(960*factor)
                for item in bar.findall("*/duration") + bar.findall("direction/offset"):
                    item.text = str(int(item.text)*factor)
            tree.find("part/measure/note").set("attack", "0.0")
            tree.find("part/measure/note").set("release", "0")
            result = self.out / f"scaled{factor}.musicxml"
            tree.write(result, encoding="utf-8")
            before = result.read_bytes()
            self.assertEqual(verify_xml(doc, result), old)
            self.assertEqual(result.read_bytes(), before)
            node = tree.find(".//backup/duration")
            node.text = str(int(node.text)+1)
            tree.write(result, encoding="utf-8")
            with self.assertRaises(ValueError):
                verify_xml(doc, result)

    def test_repeated_divisions_without_meter(self):
        doc = rhythm([960, 960, 960, 960, 960, 960])
        doc["bars"] *= 2
        tree = ET.parse(self.write(doc, "repeat"))
        bar = tree.find("part/measure[2]")
        bar.insert(0, ET.fromstring("<attributes><divisions>960</divisions></attributes>"))
        src = self.out / "same.musicxml"
        tree.write(src, encoding="utf-8")
        self.assertEqual(verify_xml(doc, src)["events"], 6)


if __name__ == "__main__":
    unittest.main()
