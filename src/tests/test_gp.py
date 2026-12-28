"""GP, MusicXML/TAB and MIDI checks for redistributable original studies only."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET
import zipfile

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/band-transcription/scripts"
sys.path.insert(0, str(SCRIPTS))
from band.fixtures import sample
from band.model import dump, read, sha, validate
from band.notation_xml import write_xml, verify_xml


# Performance actions, GP pitched attacks, GP fragments and tied destinations.
# In A three chord tones cross a barline and one continues under two new picks.
# In B two vowels each move between two target pitches without a new syllable.
EXPECTED = {
    "A": [117, 117, 121, 4, 3, 8, 2, 0, 0],
    "B": [53, 55, 55, 0, 0, 9, 0, 2, 3],
}
COUNTS = ["events", "pitches", "fragments", "ties", "acrossBar", "lyrics", "bends", "slurs", "tripletBeats"]


def edit_gp(src, dest, field, replacement, note_match=None):
    """Change one field in one serialized note. Do not depend on exporter-assigned IDs."""
    with zipfile.ZipFile(src) as original, zipfile.ZipFile(dest, "x", zipfile.ZIP_DEFLATED) as changed:
        for name in original.namelist():
            data = original.read(name)
            if name == "Content/score.gpif":
                xml = data.decode("utf-8")
                lo, hi = 0, len(xml)
                if note_match:
                    note = next(m for m in re.finditer(r'<Note\b[^>]+>.*?</Note>', xml, re.S)
                                if re.search(note_match, m[0]))
                    lo, hi = note.span()
                edit, count = re.subn(field, replacement, xml[lo:hi], count=1)
                if count != 1 or edit == xml[lo:hi]:
                    raise AssertionError("single GP mutation was not applied")
                data = (xml[:lo] + edit + xml[hi:]).encode("utf-8")
            changed.writestr(name, data)


class Exports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = os.environ.get("BT_TEST_OUTPUT")
        if base:
            cls.out = Path(base) / cls.__name__
            cls.out.mkdir(parents=True)
        else:
            tmp = tempfile.TemporaryDirectory(prefix="bt-gp-", dir=Path.cwd())
            cls.addClassCleanup(tmp.cleanup)
            cls.out = Path(tmp.name)

    def gp(self, source, score, report, *, verify=False, error=None):
        args = [os.environ.get("BT_NODE", "node"), SCRIPTS / "band/gp.cjs", source, score, report]
        inputs = [source]
        if verify:
            args.append("--verify")
            inputs.append(score)
        before = [sha(path) for path in inputs]
        p = subprocess.run(args, capture_output=True, timeout=60)
        self.assertEqual(before, [sha(path) for path in inputs])
        self.assertEqual(p.returncode, int(error is not None), p.stderr.decode("utf-8", "replace"))
        result = read(report)
        self.assertEqual(result["ok"], error is None)
        self.assertEqual(result["input"]["sha256"], sha(source))
        self.assertEqual(result["gp"]["sha256"], sha(score))
        self.assertEqual(result["status"]["gp8Native"], "not tested")
        if error:
            self.assertRegex(result["error"], error)
            self.assertRegex(result["error"], r"m\.\d+")
            self.assertRegex(result["error"], r"A-\d+")
        else:
            self.assertEqual(result["status"]["alphaTabRoundTrip"], "passed")
            self.assertEqual(result["status"]["rawGpif"], "passed")
        return result

    def export(self, doc, tag):
        validate(doc)
        source = self.out / (tag + ".json")
        score = self.out / (tag + ".gp")
        dump(source, doc)
        report = self.gp(source, score, self.out / (tag + "-export.json"))
        return source, score, report

    def test_A06_gp_targets_and_attacks(self):
        for key, answer in EXPECTED.items():
            with self.subTest(key=key):
                source, score, export = self.export(sample(key), key)
                report = self.gp(source, score, self.out / (key + "-verify.json"), verify=True)
                self.assertEqual(export["events"], report["events"])
                self.assertEqual([report["totals"][name] for name in COUNTS], answer)
                self.assertEqual(report["gpif"]["notes"], answer[2])
                notes = {e["id"]: e["notes"] for e in report["events"]}
                if key == "A":
                    self.assertEqual(notes["A-028"][0]["bend"], [[0, 0], [8, 4]])
                    self.assertEqual(notes["A-077"][0]["bend"], [[0, 0], [45, 4]])
                    self.assertEqual([(n["t"], n["d"], n["tie"]) for n in notes["A-106"]],
                                     [(3840, 3840, False), (7680, 3840, True)])
                else:
                    self.assertEqual([(b["t"], b["bpm"], b["pickup"]) for b in report["barMap"]],
                                     [(0, 96, True), (480, 96, False), (3360, 96, False),
                                      (6240, 112, False), (10080, 112, False)])
                    self.assertEqual([(n["t"], n["n"], n.get("lyric")) for n in notes["B-002"]],
                                     [(480, 66, "ai"), (1440, 69, None)])
                    self.assertEqual(notes["B-003"][0]["lyric"], "na")

    def test_A12_gp_raw_and_decoded_faults(self):
        doc = sample("A")
        source, score, _ = self.export(doc, "control")
        self.gp(source, score, self.out / "control-verify.json", verify=True)
        tied = r'<Tie origin="false" destination="true"'
        bent = r'<Property name="Bended"'
        tests = [
            ("fret", bent, r"<Fret>5</Fret>", "<Fret>6</Fret>", "fret"),
            ("tied-fret", tied, r"<Fret>0</Fret>", "<Fret>1</Fret>", "GPIF.*fret"),
            ("wrong-string", bent, r"<String>5</String>", "<String>4</String>", "A-028 missing string 1"),
            ("tie-string", tied, r"<String>1</String>", "<String>0</String>", r"m\.2 tick 3840 A-106 tie out"),
            ("tie-origin", None, r'<Tie origin="true" destination="false"\s*/>', "", "tie out"),
            ("tie-end", None, tied + r'\s*/>', "", "tie"),
            ("lyric", None, r'<Lyrics><Line>.*?</Line></Lyrics>', "", "lyric"),
            ("bend-time", bent, r'(<Property name="BendDestinationOffset"><Float>)[0-9.]+', r'\g<1>75', "bend"),
            ("bend-middle", bent, r'(<Property name="BendMiddleOffset1"><Float>)[0-9.]+', r'\g<1>3', "GPIF.*bend"),
            ("lost-bend", bent, r'<Property name="Bended">.*?</Property>', "", "bend"),
        ]
        for name, match, field, value, error in tests:
            with self.subTest(fault=name):
                changed = self.out / (name + ".gp")
                edit_gp(score, changed, field, value, match)
                self.gp(source, changed, self.out / (name + ".json"), verify=True, error=error)

    def test_A12_unison_strings_and_release(self):
        doc = sample("A")
        origin = next(e for e in doc["events"] if e["id"] == "A-106")
        doc["events"].append(dict(origin, id="A-118", string=6, fret=5))
        bend = next(e for e in doc["events"] if e["id"] == "A-028")
        bend["bend"] = [[0, 0], [0.25, 2], [0.75, 2], [1, 0]]
        source, score, report = self.export(doc, "unison")
        notes = {e["id"]: e["notes"] for e in report["events"]}
        self.assertEqual(notes["A-028"][0]["bend"], [[0, 0], [15, 4], [45, 4], [60, 0]])
        for eid, string, fret in [("A-106", 5, 0), ("A-118", 6, 5)]:
            self.assertEqual([(n["n"], n["string"], n["fret"], n["tie"]) for n in notes[eid]],
                             [(45, string, fret, False), (45, string, fret, True)])
        bad = self.out / "unison-string.gp"
        edit_gp(score, bad, r"<String>1</String>", "<String>0</String>", r'<Tie origin="false" destination="true"')
        # The importer sees the broken link first at its origin in the preceding bar.
        self.gp(source, bad, self.out / "unison-string.json", verify=True,
                error=r"m\.2 tick 3840 A-106 tie out")

    def test_A12_tab_mute_and_ties(self):
        doc = sample("A")
        control = self.out / "tab.musicxml"
        write_xml(doc, control, doc["tracks"], 6.5)
        result = verify_xml(doc, control)
        self.assertEqual((result["events"], result["targets"]), (117, 117))
        self.assertGreater(result["tab_cues"], 0)
        for fault, error in [("unmute", "TAB 重复发声"), ("wrong-fret", "弦品"), ("tie", "延音")]:
            with self.subTest(fault=fault):
                xml = ET.parse(control)
                cue = next(n for n in xml.findall(".//note") if n.find("cue") is not None
                           and n.find("notations/tied") is not None)
                if fault == "unmute":
                    cue.set("dynamics", "90")
                elif fault == "wrong-fret":
                    fret = cue.find("notations/technical/fret")
                    fret.text = str(1 + int(fret.text))
                else:
                    notation = cue.find("notations")
                    notation.remove(notation.find("tied"))
                path = self.out / (fault + ".musicxml")
                with path.open("xb") as f:
                    xml.write(f, encoding="utf-8", xml_declaration=True)
                with self.assertRaisesRegex(ValueError, "A-[0-9]+.*" + error):
                    verify_xml(doc, path)

    def test_A12_midi_triggers(self):
        import mido
        from band.render import midi

        def played(path):
            result = []
            for tr in mido.MidiFile(path).tracks:
                t = 0
                for m in tr:
                    t += m.time
                    if m.type == "note_on" and m.velocity:
                        result.append((tr.name, t, m.note, m.velocity))
            return result

        for key, count in [("A", 117), ("B", 53)]:
            path = self.out / (key + ".mid")
            midi(sample(key), path)
            events = played(path)
            self.assertEqual(len(events), count)
            if key == "A":
                self.assertEqual([(t, n) for k, t, n, _ in events if k == "bed" and t < 11520],
                                 [(3840, 45), (3840, 52), (3840, 57)])
                self.assertEqual([t for k, t, n, _ in events if k == "bed" and n == 55], [15360, 15840, 16320])
                self.assertIn(("kit", 2160, 38, 25), events)
                # Duplicate a sounding event in a separate copy. The score still has only one attack.
                mf = mido.MidiFile(path)
                tr = next(tr for tr in mf.tracks if tr.name == "bed")
                i = next(i for i, m in enumerate(tr) if m.type == "note_on" and m.note == 45)
                tr.insert(i + 1, tr[i].copy(time=0))
                bad = self.out / "double-trigger.mid"
                mf.save(bad)
                duplicate = ("bed", 3840, 45, 80)
                self.assertEqual(events.count(duplicate), 1)
                self.assertEqual(played(bad).count(duplicate), 2)
            else:
                self.assertEqual([(t, n) for k, t, n, _ in events if k == "voice" and t < 3360],
                                 [(0, 64), (480, 66), (1920, 69), (2400, 66)])


if __name__ == "__main__":
    unittest.main()
