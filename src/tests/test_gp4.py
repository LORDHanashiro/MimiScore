"""Original studies for independent drum attacks, staff placement and articulation."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile


GP = Path(__file__).resolve().parents[1] / "skills/band-transcription/scripts/band/gp.cjs"


def note(track, name, t, d, n, **fields):
    return dict(id=name, track=track, source=track, t=t, d=d, n=n, v=84, gate=.95, **fields)


def study(*events):
    tracks = [dict(id="kit", kind="drums", name="鼓", program=0),
              dict(id="keys", kind="keys", name="键盘", program=0),
              dict(id="gt", kind="guitar", name="吉他", program=26, tuning=[40, 45, 50, 55, 59, 64])]
    return dict(schema="bt/1", title="Crossing", artist="BandTranscriber", edition="Study",
                transcriber="Tests", ppq=960, offset=0, key=0,
                bars=[dict(num=4, den=4, bpm=88, ticks=3840) for _ in range(2)],
                tracks=[t for t in tracks if any(e["track"] == t["id"] for e in events)], events=events)


class GPProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if base := os.environ.get("BT_TEST_OUTPUT"):
            cls.out = Path(base) / cls.__name__
            cls.out.mkdir(parents=True)
        else:
            tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
            cls.addClassCleanup(tmp.cleanup)
            cls.out = Path(tmp.name)

    def run_gp(self, name, doc, *, fault=None, error=None):
        source = self.out / (name + ".json")
        score = self.out / (name + ".gp")
        report = self.out / (name + "-report.json")
        with source.open("x", encoding="utf8") as f:
            json.dump(doc, f, ensure_ascii=False)
        args = [os.environ.get("BT_NODE", "node"), GP, source, score, report]
        if fault:
            original, old, new = fault
            with zipfile.ZipFile(self.out / (original + ".gp")) as src, zipfile.ZipFile(score, "x") as dst:
                for member in src.namelist():
                    data = src.read(member)
                    if member == "Content/score.gpif":
                        self.assertIn(old, data)
                        data = data.replace(old, new, 1)
                    dst.writestr(member, data)
            args.append("--verify")
        before = source.read_bytes()
        p = subprocess.run(args, capture_output=True, timeout=60)
        self.assertEqual(source.read_bytes(), before)
        self.assertEqual(p.returncode, int(error is not None), p.stderr.decode("utf8", "replace"))
        result = json.loads(report.read_bytes())
        self.assertEqual(result["ok"], error is None)
        if error:
            self.assertRegex(result["error"], error)
            if not fault:
                self.assertFalse(score.exists())
        else:
            for check in ("alphaTabRoundTrip", "rawGpif"):
                self.assertEqual(result["status"][check], "passed")
        return result

    def test_drums_only_share_duration_and_keep_every_attack(self):
        doc = study(note("kit", "sn", 0, 240, 38),
                    note("kit", "kick", 0, 480, 36),
                    note("kit", "ride", 480, 2880, 51),
                    note("kit", "kick2", 960, 960, 36),
                    note("kit", "kick3", 1280, 320, 36),
                    note("kit", "hat", 1920, 540, 42),
                    note("kit", "crash", 3600, 960, 49),
                    note("keys", "low", 0, 240, 48),
                    note("keys", "held", 0, 4320, 59, staccato=True))
        report = self.run_gp("kit", doc)
        rows = {e["id"]: e["notes"] for e in report["events"]}
        self.assertEqual({d["id"]: (d["sourceTicks"], d["gpTicks"]) for d in report["drumDurations"]},
                         {"kick": (480, 240), "ride": (2880, 480), "kick2": (960, 320),
                          "hat": (540, 480), "crash": (960, 240)})
        for e in doc["events"]:
            if e["track"] == "kit":
                self.assertEqual([(n["t"], n["n"], n["tie"]) for n in rows[e["id"]]],
                                 [(e["t"], e["n"], False)])
        self.assertEqual(sum(n["d"] for n in rows["held"]), 4320)
        self.assertTrue(all(n["tie"] for n in rows["held"][1:]))
        self.assertEqual([n["t"] for n in rows["held"] if n.get("staccato")], [0])
        self.run_gp("false-tie", doc, fault=("kit", b"</Note>", b'<Tie origin="true" destination="false"/></Note>'),
                    error=r"kit .*tie out")

    def test_hand_overrides_and_middle_c(self):
        doc = study(note("keys", "default-low", 0, 960, 59),
                    note("keys", "default-high", 0, 960, 60),
                    note("keys", "left", 960, 960, 64, hand="L"),
                    note("keys", "right", 960, 960, 52, hand="R"))
        report = self.run_gp("hands", doc)
        self.assertEqual({e["id"]: [n["staff"] for n in e["notes"]] for e in report["events"]},
                         {"default-low": [2], "default-high": [1], "left": [2], "right": [1]})
        self.run_gp("bad-hand", study(note("keys", "wrong", 0, 960, 59, hand="X")), error="wrong .*hand")

    def test_tied_hammer_pull_across_bar_and_raw_flag_loss(self):
        doc = study(note("gt", "pick", 2400, 1440, 65, string=1, fret=1, legatoToNext=True),
                    note("gt", "hammer", 3840, 480, 68, string=1, fret=4, legatoToNext=True),
                    note("gt", "pull", 4320, 960, 64, string=1, fret=0, staccato=True, accent=True),
                    note("gt", "pedal", 2880, 1440, 60, string=2, fret=1))
        report = self.run_gp("links", doc)
        rows = {e["id"]: e["notes"] for e in report["events"]}
        self.assertEqual([n["t"] for n in rows["pick"] if n.get("legatoToNext")], [2880])
        self.assertEqual(rows["hammer"][0]["legatoFrom"], "pick")
        self.assertEqual(rows["pull"][0]["legatoFrom"], "hammer")
        self.assertEqual(report["totals"]["hammerPull"], 2)
        self.assertEqual(report["totals"]["staccato"], 1)
        self.run_gp("no-dot", doc, fault=("links", b"<Accent>9</Accent>", b"<Accent>8</Accent>"),
                    error="pull staccato")
        result = self.run_gp("no-target", doc,
                             fault=("links", b'<Property name="HopoDestination"><Enable/></Property>', b""),
                             error="GPIF .*hammer hammer/pull end")
        self.assertEqual(result["status"]["alphaTabRoundTrip"], "passed")
        self.assertEqual(result["status"]["rawGpif"], "failed")

    def test_ambiguous_attacks_and_invalid_links_rejected(self):
        self.run_gp("duplicate", study(note("kit", "a", 0, 240, 38), note("kit", "b", 0, 480, 38)),
                    error="overlapping string/drum")
        first = note("gt", "pick", 0, 480, 65, string=1, fret=1, legatoToNext=True)
        self.run_gp("dead", study(first, note("gt", "muted", 480, 480, 66, string=1, fret=2, dead=True)),
                    error="pick legatoToNext")
        for name, t, s, fret, n in [("gap", 960, 1, 2, 66), ("unison", 480, 1, 1, 65),
                                     ("other-string", 480, 2, 2, 61)]:
            with self.subTest(name=name):
                self.run_gp(name, study(first, note("gt", "next", t, 480, n, string=s, fret=fret)),
                            error="pick legatoToNext")


if __name__ == "__main__":
    unittest.main()
