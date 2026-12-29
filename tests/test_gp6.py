"""Paired GPIF cases. XML spelling, unrequested effects, and tuplet continuity."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile
from xml.etree import ElementTree as ET

GP = Path(__file__).resolve().parents[1] / "skills/mimiscore/scripts/band/gp.cjs"
ENTRY = "Content/score.gpif"


def voice():
    return dict(schema="bt/1", ppq=960, key=0, title="Echo", offset=0,
                tracks=[dict(id="v", name="Vox", kind="voice", program=0)],
                bars=[dict(num=2, den=4, ticks=1920, bpm=90)],
                events=[dict(id="a", track="v", source="v", t=0, d=240, n=60, v=96, gate=1.0),
                        dict(id="b", track="v", source="v", t=240, d=320, n=62, v=96, gate=1.0),
                        dict(id="c", track="v", source="v", t=560, d=1360, n=64, v=96, gate=1.0)])


class GPStructure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("BT_TEST_OUTPUT"):
            cls.out = Path(os.environ["BT_TEST_OUTPUT"]) / cls.__name__
            cls.out.mkdir(parents=True)
        else:
            tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
            cls.addClassCleanup(tmp.cleanup)
            cls.out = Path(tmp.name)
        cls.node = os.environ.get("BT_NODE", "node")
        cls.source = cls.out / "echo.json"
        cls.source.write_text(json.dumps(voice()), encoding="utf8")
        cls.gp = cls.out / "echo.gp"
        report = cls.out / "echo-result.json"
        subprocess.run([cls.node, GP, cls.source, cls.gp, report], check=True, capture_output=True, timeout=60)
        cls.result = json.loads(report.read_bytes())
        with zipfile.ZipFile(cls.gp) as z:
            cls.text = z.read(ENTRY).decode("utf8")

    def verify(self, case, old, new, error=None, warning=None):
        self.assertIn(old, self.text)
        payload = self.text.replace(old, new, 1).encode("utf8")
        target = self.out / (case + ".gp")
        result = self.out / (case + ".json")
        with zipfile.ZipFile(self.gp) as orig, zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as changed:
            for key in orig.namelist():
                changed.writestr(key, payload if key == ENTRY else orig.read(key))
        data = target.read_bytes()
        job = subprocess.run([self.node, GP, self.source, target, result, "--verify"],
                             timeout=60, capture_output=True)
        self.assertEqual(data, target.read_bytes())
        r = json.loads(result.read_bytes())
        self.assertEqual(job.returncode, int(bool(error)), job.stderr)
        if error:
            self.assertRegex(r["error"], error)
        else:
            self.assertTrue(r["ok"])
            if warning:
                self.assertRegex(" ".join(r["warnings"]), warning)
            else:
                self.assertFalse(r["warnings"])
        return r

    def test_equivalent_xml(self):
        for case, old, new in [
            ("id", '<Note id="0"', '<Note id = "0"'),
            ("prop", 'name="ConcertPitch"', 'name = "ConcertPitch"'),
            ("tie-space", 'origin="true"', 'origin = "true"'),
            ("midi", '<Number>60</Number>', '<Number>&#54;0</Number>'),
            ("path", '<Path><![CDATA[Midi/0]]></Path>', '<Path>Midi&#47;0</Path>'),
            ("type", '<Type>acousticPiano</Type>', '<Type>acoustic&#80;iano</Type>'),
        ]:
            with self.subTest(case=case):
                self.assertEqual(ET.tostring(ET.fromstring(self.text)),
                                 ET.tostring(ET.fromstring(self.text.replace(old, new, 1))))
                self.verify(case, old, new)

    def test_unrequested_instructions(self):
        for key, text, parent in [
            ("Tremolo", "1/16", "Beat"), ("Trill", "63", "Note"),
            ("Fadding", "FadeIn", "Beat"), ("LetRing", "", "Note"),
            ("Vibrato", "Slight", "Note"), ("Ornament", "Turn", "Note"),
        ]:
            with self.subTest(key=key):
                end = "</" + parent + ">"
                self.verify(key, end, f"<{key}>{text}</{key}>" + end, error=key)
        self.verify("unknown", "</Note>", "<FutureEffect>1</FutureEffect></Note>", warning="FutureEffect")
        midi = '<Property name="Midi"><Number>60</Number></Property>'
        self.verify("property", midi, midi + '<Property name="LetRing"><Enable/></Property>', warning="LetRing")

    def test_ambiguous_fields_and_dtd(self):
        self.verify("accent", "</Note>", "<Accent>0</Accent><Accent>1</Accent></Note>", error="Accent|staccato")
        self.verify("tie", "</Note>", '<Tie origin="false" destination="false"/>' * 2 + "</Note>", error="Tie")
        self.verify("types", "<Type>acousticPiano</Type>",
                    "<Type>acousticPiano</Type><Type>electricBass</Type>", error="Type")
        self.verify("dtd", "<GPIF>", "<!DOCTYPE GPIF><GPIF>", error="DTD")

    def test_group_closes_before_binary_fragment(self):
        self.assertEqual(self.result["totals"]["pitches"], 3)
        self.assertEqual(self.result["totals"]["ties"], 1)
        fragments = [(n["t"], n["d"], n["tie"]) for e in self.result["events"] for n in e["notes"]]
        self.assertEqual(fragments, [(0, 240, False), (240, 320, False),
                                     (560, 640, False), (1200, 720, True)])
        doc = ET.fromstring(self.text)
        refs = {r.get("id"): r.find("PrimaryTuplet") is not None for r in doc.findall("./Rhythms/Rhythm")}
        self.assertEqual([refs[b.get("ref")] for b in doc.findall("./Beats/Beat/Rhythm")], [False, True, True, False])

    def test_rest_closes_group_without_ties(self):
        doc = voice()
        doc["events"].pop()
        source, gp, report = (self.out / n for n in ("rests.json", "rests.gp", "reads.json"))
        source.write_text(json.dumps(doc), encoding="utf8")
        subprocess.run([self.node, GP, source, gp, report], check=True, capture_output=True, timeout=60)
        summary = json.loads(report.read_bytes())["totals"]
        self.assertEqual([summary["pitches"], summary["ties"], summary["tripletBeats"]], [2, 0, 2])
        with zipfile.ZipFile(gp) as z:
            score = ET.fromstring(z.read(ENTRY))
        refs = {r.get("id"): (r.findtext("NoteValue"), r.find("PrimaryTuplet") is not None)
                for r in score.findall("./Rhythms/Rhythm")}
        rests = [refs[b.find("Rhythm").get("ref")] for b in score.findall("./Beats/Beat") if not b.findtext("Notes")]
        self.assertEqual(rests, [("Quarter", True), ("Eighth", False)])


if __name__ == "__main__":
    unittest.main()
