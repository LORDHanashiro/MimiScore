"""Original, self-contained print regressions, with optional MuseScore rendering."""
import copy
import os
from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/mimiscore/scripts"))
from band.fixtures import sample
from band.model import validate
from band.notation import (_balance, _breaks, _cost, _orphan_breaks, _tab_gaps, _timing,
                           layout_settings, produce)
from band.notation_xml import verify_xml, write_xml


def score():
    doc = sample("A")
    doc["tracks"] = [t for t in doc["tracks"] if t["id"] in ("lead", "kit", "keys")]
    doc["events"] = []

    def hit(k, t, d, n, v=85, **kwargs):
        doc["events"].append(dict(id=f"test{len(doc['events'])}", source=k, track=k, t=t, d=d,
                                  n=n, v=v, gate=.78, **kwargs))

    hit("keys", 0, 960, 65, hand="L", staccato=True)
    hit("keys", 0, 960, 56, hand="R")
    hit("keys", 960, 960, 59)
    hit("keys", 960, 960, 60)
    hit("kit", 0, 960, 49, 110)
    hit("kit", 0, 240, 38, 31, ghost=True)
    hit("kit", 0, 480, 36)
    hit("kit", 0, 240, 44)
    hit("kit", 480, 240, 38, 101)
    hit("lead", 360, 2040, 76, string=1, fret=12, legatoToNext=True)
    hit("lead", 2400, 480, 79, string=1, fret=15, legatoToNext=True)
    hit("lead", 2880, 960, 76, string=1, fret=12)
    doc["layout"] = {"lead": {"pageAfter": [3], "spreadAfter": [1], "staffMm": 7,
                              "measureSpacing": 1.4, "avoidTurnAfter": [2]}}
    validate(doc)
    return doc


class PrintFour(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)

    def test_actions_and_corruption(self):
        doc = score()
        baseline = copy.deepcopy(doc)
        path = self.path / "study.musicxml"
        write_xml(doc, path, doc["tracks"], 6)
        stats = verify_xml(doc, path)
        self.assertEqual(doc, baseline)
        self.assertEqual(stats["keyboard"], {"L": 2, "R": 2})
        self.assertEqual((stats["drum_attacks"], stats["staccato"], stats["legato"]), (5, 1, 2))
        tree = ET.parse(path)
        lead, drum, keys = tree.findall("part")
        drum_hits = [n for n in drum.findall(".//note") if n.find("unpitched") is not None]
        self.assertEqual(sorted(int(n.findtext("duration")) for n in drum_hits), [240, 240, 240, 480, 960])
        self.assertEqual(len({n.findtext("voice") for n in drum_hits}), 4)
        cues = [n for n in lead.findall(".//note") if n.find("cue") is not None]
        self.assertEqual([int(n.findtext("duration")) for n in cues], [120, 1920, 480, 960])
        self.assertIsNotNone(cues[1].find('notations/technical/hammer-on[@type="start"]'))
        self.assertIsNotNone(cues[2].find('notations/technical/pull-off[@type="start"]'))
        self.assertEqual(len(drum.findall('.//notehead[@parentheses="yes"]')), 1)
        keyed = [n for n in keys.findall(".//note") if n.find("pitch") is not None]
        self.assertEqual([int(n.findtext("staff")) for n in keyed], [1, 1, 2, 2])
        key = next(n for n in keyed if n.findtext("pitch/step") == "F")
        # Change both the embedded source staff and the visually selected staff.
        key.set("id", key.get("id").replace("_2_", "_1_"))
        key.find("staff").text = "1"
        key.find("voice").text = "1"
        tree.write(self.path / "switched.xml", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "分手"):
            verify_xml(doc, self.path / "switched.xml")
        for tag, reason in [("hammer-on", "击勾弦"), ("staccato", "断音"), ("notehead", "轻击")]:
            with self.subTest(tag=tag):
                tree = ET.parse(path)
                tree.find(".//" + tag).tag = "wrong"
                tree.write(self.path / "tampered.xml", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, reason):
                    verify_xml(doc, self.path / "tampered.xml")

    def test_settings_follow_printed_pickup(self):
        doc = sample("B")
        doc["layout"] = {"full": {"pageAfter": [0], "lineAfter": [1], "spreadAfter": [3]}}
        opt = layout_settings(doc)["full"]
        self.assertEqual(_breaks(doc, None, opt), {0: "page", 1: "line", 3: "page"})
        for invalid in ([], {"missing": {}}, {"full": {"other": 1}}, {"full": {"pageAfter": [4]}},
                        {"full": {"spreadAfter": [2], "avoidTurnAfter": [2]}},
                        {"full": {"lineAfter": [1, 1]}}, {"full": {"staffMm": True}},
                        {"full": {"minTurnSeconds": -1}}, {"full": {"minTabGapMm": float("nan")}}):
            with self.subTest(layout=invalid), self.assertRaises(ValueError):
                layout_settings(dict(doc, layout=invalid))

    def test_flexible_cut_and_orphans(self):
        doc = score()
        _, gap = _timing(doc, doc["tracks"][0])
        self.assertEqual(gap(1)["before_s"], 0)
        self.assertGreater(gap(1)["after_s"], 1)
        pages = [1, 1, 1, 1, 2]
        elements = [ET.Element("e", page=str(p), y=str(i//2), sx="10") for i, p in enumerate(pages)]
        opt = {"avoidTurnAfter": [4]}
        self.assertEqual(_orphan_breaks([0, 4, 5], {}), {2: "line"})
        self.assertEqual(_orphan_breaks([0, 4, 5], {3: "line"}), {})
        self.assertNotIn((3, "page"), _balance(pages, elements, gap, doc, opt, set(), True))
        self.assertLess(_cost([1, 1, 1, 2, 2], elements, gap, doc, opt, set()),
                        _cost(pages, elements, gap, doc, opt, set()))

    def test_touching_tab_brackets(self):
        from band.pdf_proof import Point

        def bracket(x, w):
            a, b, c, d = Point(x, 1), Point(x+w, 2), Point(x+w, 6), Point(x, 7)
            return {"items": [("c", a, b, c, d), ("c", d, c, b, a)], "type": "fs", "width": .2}

        class Page:
            def get_drawings(self):
                return [bracket(10, 1.4), bracket(12, -1.4), bracket(20, 1.4), bracket(32, -1.4)]

            def get_texttrace(self):
                return [dict(font="FreeSans", chars=[(49,)], bbox=(x, 1, x+4, 7))
                        for x in [5, 13, 33]]

        gaps = _tab_gaps(Page(), .35)
        self.assertEqual(len(gaps["review"]), 1)
        self.assertLess(gaps["tightest"]["gap_mm"], 0)

    @unittest.skipUnless(os.environ.get("BT_MUSESCORE"), "MuseScore is optional")
    def test_measured_layout(self):
        doc = score()
        reports = produce(doc, self.path)["scores"]
        lead = reports["lead"]
        self.assertEqual([p["bars"] for p in lead["pages"]], [[1, 1], [2, 3], [4, 5]])
        self.assertEqual([t["spread"] for t in lead["turns"]], [True, False])
        self.assertEqual(lead["avoid_conflicts"], [])
        self.assertEqual(lead["single_bar_pages"], [1])
        self.assertGreaterEqual(lead["pages"][0]["tab_gap"]["curves"], 2)
        self.assertEqual(reports["full"]["xml"]["drum_attacks"], 5)


if __name__ == "__main__":
    unittest.main()
