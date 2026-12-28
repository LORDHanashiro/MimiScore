"""Reference intake uses generated studies and no third-party scores."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

import mido

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/band-transcription/scripts"
sys.path.insert(0, str(SCRIPTS))
from band.fixtures import sample
from band.intake import inspect_score
from band.model import dump, sha


class Intake(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = os.environ.get("BT_TEST_OUTPUT")
        if base:
            cls.out = Path(base) / cls.__name__
            cls.out.mkdir(parents=True)
        else:
            tmp = tempfile.TemporaryDirectory(prefix="bt-intake-", dir=Path.cwd())
            cls.addClassCleanup(tmp.cleanup)
            cls.out = Path(tmp.name)

    def inspect(self, file, **kwargs):
        before = sha(file)
        listing = set(self.out.iterdir())
        try:
            result = inspect_score(file, **kwargs)
        finally:
            self.assertEqual(sha(file), before)
            self.assertEqual(set(self.out.iterdir()), listing)
        self.assertEqual(result["sha256"], before)
        self.assertIn("原混", result["warnings"][0])
        self.assertNotIn(str(self.out), json.dumps(result, ensure_ascii=False, allow_nan=False))
        return result

    def test_gp_written_grid(self):
        doc = sample("B")
        doc["bars"][3]["label"] = "Hook"
        src, gp = self.out / "B.json", self.out / "试读 B.gp"
        dump(src, doc)
        subprocess.run([os.environ.get("BT_NODE", "node"), SCRIPTS / "band/gp.cjs",
                        src, gp, self.out / "export.json"], capture_output=True, timeout=60, check=True)
        result = self.inspect(gp, offset_seconds=1.25)
        tracks = result["tracks"]
        self.assertEqual([t["notes"] for t in tracks], [9, 6, 6, 6, 20, 6, 2])
        self.assertEqual(tracks[2]["staves"][0]["tuning"], [64, 59, 55, 50, 45, 38])
        self.assertEqual(tracks[3]["staves"][0]["tuning"], [43, 38, 33, 28, 23])
        self.assertTrue(tracks[4]["staves"][0]["percussion"])
        self.assertIsNone(tracks[0]["staves"][0]["tuning"])
        self.assertEqual([s["tuning"] for s in tracks[5]["staves"]], [None, None])
        self.assertEqual(result["pickup_bars"], [1])
        self.assertEqual(result["bar_count"], 5)
        self.assertEqual([(m["tick"], m["bpm"]) for m in result["tempo_changes"]], [(0, 96), (6240, 112)])
        self.assertEqual([(m["bar"], m["denominator"]) for m in result["time_signatures"]], [(1, 8), (4, 4)])
        self.assertEqual(result["markers"], [dict(bar=4, tick=6240, seconds=4.0625,
                                                 aligned_seconds=5.3125, text="Hook")])
        self.assertEqual(tracks[1]["first"]["aligned_seconds"], 5.3125)
        self.assertAlmostEqual(result["duration_seconds"], 4.0625 + 8 * 60 / 112, places=6)
        self.assertEqual(result["anchors"][-1]["bar"], 5)

    def test_midi_tempo_inside_sustained_bar(self):
        file = self.out / "口令.MID"
        midi = mido.MidiFile(type=1, ticks_per_beat=480, charset="utf-8")
        conductor = midi.add_track("Practice")
        conductor.extend([
            mido.MetaMessage("time_signature", numerator=3, denominator=4, time=1920),
            mido.MetaMessage("set_tempo", tempo=1_000_000, time=480),
            mido.MetaMessage("marker", text="Return\nA", time=960),
        ])
        part = midi.add_track("贝斯")
        part.extend([
            mido.Message("note_on", velocity=70, note=40),
            mido.Message("note_on", velocity=0, note=40, time=3360),
            mido.Message("note_on", velocity=75, note=43),
            mido.Message("note_off", note=43, time=1440),
        ])
        midi.save(file)
        result = self.inspect(file, offset_seconds=-0.5)
        self.assertEqual(result["bar_count"], 3)
        self.assertEqual(result["no_attack_bars"], [[2, 2]])
        self.assertEqual(result["duration_seconds"], 7.5)
        self.assertEqual(result["tracks"][1]["name"], "贝斯")
        self.assertEqual([t["notes"] for t in result["tracks"]], [0, 2])
        self.assertIsNone(result["tracks"][0]["last"])
        self.assertEqual(result["tracks"][1]["last"]["seconds"], 4.5)
        self.assertEqual(result["tracks"][1]["first"]["aligned_seconds"], -0.5)
        self.assertEqual(result["markers"], [dict(bar=3, tick=3360, text="Return A",
                                                 seconds=4.5, aligned_seconds=4.0)])
        self.assertEqual(result["tempo_changes"][1]["seconds"], 2.5)
        self.assertEqual(result["time_signatures"][1]["bar"], 2)

    def test_gp_tie_has_no_new_attack(self):
        doc = sample("B")
        doc["events"] = [e for e in doc["events"] if not 3360 <= e["t"] < 6240
                         and not (e["track"] == "bass" and e["t"] == 1920)]
        next(e for e in doc["events"] if e["track"] == "bass")["d"] = 5760
        src, gp = self.out / "tie.json", self.out / "tie.gp"
        dump(src, doc)
        subprocess.run([os.environ.get("BT_NODE", "node"), SCRIPTS / "band/gp.cjs",
                        src, gp, self.out / "tie-report.json"], capture_output=True, timeout=60, check=True)
        result = self.inspect(gp)
        self.assertEqual(result["no_attack_bars"], [[3, 3]])
        self.assertEqual(result["tracks"][3]["notes"], 3)

    def test_unsuitable_candidates(self):
        bad = {"fake.gp": b"not a score", "short.gp": b"PK\x03\x04",
               "unsupported.exe": b"", "truncated.mid": b"MThd\x00",
               "oversize.midi": bytes(1024 * 1024 + 1)}
        for name, payload in bad.items():
            with self.subTest(file=name):
                file = self.out / name
                file.write_bytes(payload)
                with self.assertRaises(ValueError):
                    self.inspect(file)
        gp = self.out / "unexpected.gp"
        with zipfile.ZipFile(gp, "x") as z:
            z.writestr("other/score.gpif", "not GPIF")
        with self.assertRaisesRegex(ValueError, "score.gpif"):
            self.inspect(gp)
        midi = self.out / "independent.mid"
        song = mido.MidiFile(type=2)
        song.add_track()
        song.save(midi)
        with self.assertRaisesRegex(ValueError, "0/1"):
            self.inspect(midi)
        with self.assertRaisesRegex(ValueError, "偏移"):
            self.inspect(midi, offset_seconds=float("nan"))
