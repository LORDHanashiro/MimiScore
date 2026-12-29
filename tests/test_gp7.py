"""Serialized GP articulation, sounding duration and drum voice counterexamples."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_gp4 import GP, note, study


class GPPerformance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if base := os.environ.get("BT_TEST_OUTPUT"):
            cls.out = Path(base) / cls.__name__
            cls.out.mkdir(parents=True)
        else:
            tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
            cls.addClassCleanup(tmp.cleanup)
            cls.out = Path(tmp.name)

    def run_case(self, name, doc, *, edit=None, error=None):
        source, score, report = (self.out / (name + s) for s in (".json", ".gp", "-report.json"))
        source.write_text(json.dumps(doc), encoding="utf8")
        args = [os.environ.get("BT_NODE", "node"), GP, source, score, report]
        if edit:
            old, key, value = edit
            with zipfile.ZipFile(self.out / (old + ".gp")) as src, zipfile.ZipFile(score, "x") as dst:
                for member in src.namelist():
                    data = src.read(member)
                    if member == "Content/score.gpif":
                        self.assertIn(key, data)
                        data = data.replace(key, value, 1)
                    dst.writestr(member, data)
            args.append("--verify")
        proc = subprocess.run(args, capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, int(bool(error)), proc.stderr)
        result = json.loads(report.read_bytes())
        if error:
            self.assertRegex(result["error"], error)
        return result

    def test_two_drum_voices_preserve_attacks(self):
        pair = study(dict(note("kit", "kick", 0, 480, 36), v=111),
                     dict(note("kit", "hat", 0, 480, 42), v=47))
        result = self.run_case("duet", pair)
        self.assertEqual({e["id"]: e["notes"][0]["alphaVelocity"] for e in result["events"]},
                         {"kick": 111, "hat": 47})
        with zipfile.ZipFile(self.out / "duet.gp") as z:
            x = ET.fromstring(z.read("Content/score.gpif"))
        voices = x.findtext("./Bars/Bar/Voices")
        self.assertEqual(len([i for i in voices.split() if i != "-1"]), 2)
        self.run_case("missing", pair, edit=("duet", voices.encode(), (voices.split()[0]+" -1 -1 -1").encode()),
                      error="voice|dynamic|chord size")
        pair["events"][1]["v"] = 111
        equal = self.run_case("equal", pair)
        self.assertEqual([e["notes"][0]["voice"] for e in equal["events"]], [1, 1])
        pair["events"][1].update(id="snare", n=38, v=47)
        roll = self.run_case("roll", pair)
        self.assertEqual([e["notes"][0]["alphaVelocity"] for e in roll["events"]], [111, 47])

    def test_explicit_bend_target(self):
        doc = study(note("gt", "rise", 0, 960, 66, string=1, fret=2, bendTarget=2,
                         bend=[[0, 0], [.5, 1.7], [1, 1.7]]))
        result = self.run_case("target", doc)
        n = result["events"][0]["notes"][0]
        self.assertEqual(n["bend"], [[0, 0], [30, 4]])
        self.assertAlmostEqual(n["alphaPitch"]["high"], 2, places=2)

    def test_mixer_and_ghost(self):
        doc = study(dict(note("kit", "light", 0, 480, 42), v=40),
                    note("kit", "snare", 480, 480, 38, ghost=True))
        r = self.run_case("ghost", doc)
        self.assertEqual(r["totals"]["ghost"], 1)
        self.assertTrue(r["events"][1]["notes"][0]["ghost"])
        self.run_case("plain", doc, edit=("ghost", b"<AntiAccent>normal</AntiAccent>", b""), error="ghost")
        self.run_case("muted", doc, edit=("ghost", b"0.6875", b"0"), error="volume|mixer")
        self.run_case("balance", doc, edit=("ghost", b"0.5 0.6875", b"0 0.6875"), error="balance|mixer")

    def test_rebend_and_zero_target(self):
        doc = study(note("gt", "turn", 0, 960, 69, string=1, fret=5,
                         bend=[[0, 0], [.25, 2], [.5, 0], [.75, 2], [1, 2]]))
        r = self.run_case("repeat", doc)
        self.assertEqual(r["totals"]["pitches"], 1)
        ns = r["events"][0]["notes"]
        self.assertEqual([n["tie"] for n in ns], [False, True])
        self.assertEqual(ns[0]["bend"][-1][1], 0)
        self.assertEqual(ns[1]["bend"][-1][1], 4)
        doc["events"][0]["bend"] = [[0, 2], [.33, 0], [.67, 2], [1, 2]]
        r = self.run_case("unsplit", doc)
        self.assertTrue(r["reviewRequired"])
        self.assertEqual(r["reviewIssues"][0]["id"], "turn")
        doc["events"][0]["bendTarget"] = 0
        r = self.run_case("zero", doc)
        self.assertEqual(r["totals"]["bends"], 0)

    def test_gate_and_slide(self):
        doc = study(dict(note("gt", "dot", 0, 960, 65, string=1, fret=1, staccato=True), gate=.9),
                    dict(note("gt", "long", 960, 960, 65, string=1, fret=1), gate=.9),
                    note("gt", "exit", 1920, 960, 67, string=1, fret=3, slide="down"))
        result = self.run_case("gate", doc)
        notes = {e["id"]: e["notes"][0] for e in result["events"]}
        self.assertEqual([notes[k]["alphaTicks"] for k in ("dot", "long")], [480, 960])
        issues = {(i["id"], i["reason"]): i for i in result["playbackReview"]}
        self.assertNotIn(("dot", "duration"), issues)
        self.assertEqual(issues["long", "duration"]["masterTicks"], 864)
        self.assertEqual(issues["exit", "slideOut"]["direction"], "down")
        self.assertEqual(notes["exit"]["slide"], "down")
        self.assertAlmostEqual(notes["exit"]["alphaPitch"]["low"], -3, places=2)

    def test_intermediate_hold(self):
        d=study(note("gt","shelf",0,1920,69,string=1,fret=5,bendTarget=2,
                     bend=[[0,0],[.25,1],[.75,1],[1,2]]))
        d["tracks"][0]["pan"]=-1
        r=self.run_case("shelf",d)
        self.assertTrue(r["reviewRequired"])
        self.assertIn("bendHoldChanged",[i["reason"] for i in r["reviewIssues"]])
        self.assertTrue(any("WAV-only" in s for s in r["warnings"]))
        d["events"][0].update(d=3840,bend=[[0,0],[.375,1],[.625,1],[1,2]])
        self.assertIn("bendHoldChanged",[i["reason"] for i in self.run_case("oneBeat",d)["reviewIssues"]])
        d["events"][0]["bend"]=[[0,0],[.25,2],[1,2]]
        self.assertFalse(self.run_case("simple",d)["reviewRequired"])

    def test_resaved_timing_is_not_a_changed_bend(self):
        doc = study(note("gt", "release", 0, 960, 66, string=1, fret=2,
                         bend=[[0, 0], [.45, 1], [34/60, 1], [1, 0]]))
        original = self.run_case("release", doc)
        self.assertEqual(original["events"][0]["notes"][0]["bend"], [[0, 0], [27, 2], [34, 2], [60, 0]])
        self.assertAlmostEqual(original["events"][0]["notes"][0]["alphaPitch"]["high"], 1, places=2)
        key = b"<Float>56.666666666666664</Float>"
        restored = self.run_case("rounded", doc, edit=("release", key, b"<Float>56.666668</Float>"))
        self.assertEqual(restored["gpif"]["bends"], 1)
        self.run_case("shifted", doc, edit=("release", key, b"<Float>56.667</Float>"), error="bend")
        self.run_case("height", doc, edit=("release", b"<Float>50</Float>", b"<Float>75</Float>"), error="bend")
        self.run_case("flag", doc, edit=("release", b'<Property name="Bended"><Enable/>',
                                         b'<Property name="Bended">'), error="bend")


if __name__ == "__main__":
    unittest.main()
