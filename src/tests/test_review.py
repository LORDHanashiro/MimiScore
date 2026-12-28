"""Independent performance key and paired fault checks for the two original studies."""
import copy
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/band-transcription/scripts"))
from band.fixtures import sample
from band.model import Clock, convert, dump, hashobj, read, validate
from band.review import compare, issues


# Written in score ticks, independently of the clock / export / comparison code.
# Tick 0 is the beginning of the pickup. BPM counts quarter notes in both meters.
TIME_B = [
    (0, 0.35, "1+0"), (480, 0.6625, "2+0"), (3360, 2.5375, "3+0"),
    (6240, 4.4125, "4+0"), (6560, 4.59107142857143, "4+320"),
    (6880, 4.76964285714286, "4+640"), (10080, 6.55535714285714, "5+0"),
    (13920, 8.69821428571429, "5+3840")
]


def note(doc, event_id):
    return next(e for e in doc["events"] if e["id"] == event_id)


def attacks(doc, part, lo=0, hi=20000):
    return sorted((e["t"], e["d"], e["n"]) for e in doc["events"]
                  if e["track"] == part and lo <= e["t"] < hi)


def workspace(cls):
    base = os.environ.get("BT_TEST_OUTPUT")
    if base:
        folder = Path(base) / cls.__name__
        folder.mkdir(parents=True)
        return folder
    tmp = tempfile.TemporaryDirectory(prefix="bt-review-", dir=Path.cwd())
    cls.addClassCleanup(tmp.cleanup)
    return Path(tmp.name)


class Review(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = workspace(cls)
        for key in ("A", "B"):
            dump(cls.out / (key + ".json"), sample(key))

    def pair(self, name, ref, candidate, expected):
        """Every fault has a clean positive control. Preserve actuals before assertions."""
        before = hashobj([ref, candidate])
        good = compare(ref, copy.deepcopy(ref))
        self.assertTrue(good["ok"], good)
        self.assertEqual(good["differences"], [])
        dump(self.out / (name + "-input.json"), candidate)
        result = compare(ref, candidate)
        dump(self.out / (name + ".json"), dict(expected=expected, result=result))
        self.assertEqual(hashobj([ref, candidate]), before)
        self.assertFalse(result["ok"], name)
        actual = [(x["id"], x["field"], x["pos"]) for x in result["differences"]]
        for item in expected:
            self.assertIn(item, actual, name)
        return result

    def test_A02_roundtrip_edit_and_source(self):
        for key, size, parts in [("A", 117, 6), ("B", 53, 7)]:
            doc = read(self.out / (key + ".json"))
            self.assertEqual(doc, sample(key))
            self.assertEqual(validate(doc)["events"], size)
            self.assertEqual(len(doc["tracks"]), parts)
            clone = copy.deepcopy(doc)
            clone["events"].reverse()
            self.assertTrue(compare(doc, clone)["ok"])  # ID match, no order dependency
            event = note(clone, "A-028" if key == "A" else "B-037")
            event["v"] = 55
            dump(self.out / (key + "-edit.json"), clone)
            changed = read(self.out / (key + "-edit.json"))
            self.assertEqual(note(changed, event["id"])["v"], 55)
            self.assertEqual(note(changed, event["id"])["source"], "lead" if key == "A" else "answer")
            self.assertEqual(len(compare(doc, changed)["differences"]), 1)
        doc = sample("B")
        self.assertEqual({e["source"] for e in doc["events"] if e["track"] == "lead"}, {"lead", "answer"})
        changed = copy.deepcopy(doc)
        note(changed, "B-037")["source"] = "lead"
        self.pair("lost-source", doc, changed, [("B-037", "source", "5+0")])
        with self.assertRaisesRegex(ValueError, "版本"):
            convert(dict(doc, schema="bt/99"), {})

    def test_A02_invalid_identity_and_fields(self):
        doc = sample("A")
        for k, value, msg in [("id", "A-001", "ID"), ("source", "", "来源"), ("fret", 6, "弦品"),
                              ("d", 0, "时值"), ("bend", [[0.6, 0], [0.5, 2]], "曲线")]:
            with self.subTest(k=k):
                bad = copy.deepcopy(doc)
                note(bad, "A-028")[k] = value
                with self.assertRaisesRegex(ValueError, msg):
                    validate(bad)
                result = compare(doc, bad)
                self.assertFalse(result["ok"])
                self.assertIn(msg, result["issues"][0]["message"])
        self.assertFalse(compare(doc, dict(doc, schema="bt/99"))["ok"])
        bad = copy.deepcopy(doc)
        del note(bad, "A-028")["id"]
        self.assertFalse(compare(doc, bad)["ok"])

    def test_A03_pickup_meter_tempo_triplets_end(self):
        doc = sample("B")
        clock = Clock(doc)
        self.assertEqual([(b["num"], b["den"], b["bpm"]) for b in doc["bars"]],
                         [(6, 8, 96)] * 3 + [(4, 4, 112)] * 2)
        self.assertEqual(attacks(doc, "lead", 6240, 7200),
                         [(6240, 320, 66), (6560, 320, 67), (6880, 320, 69)])
        for t, secs, pos in TIME_B:
            self.assertAlmostEqual(clock.sec(t), secs, places=10)
            self.assertEqual(clock.tick(secs), t)
            self.assertEqual(clock.tick(round(44100 * secs) / 44100), t)
            self.assertEqual(clock.pos(t), pos)
        for t in range(13921):
            self.assertEqual(clock.tick(clock.sec(t)), t)
        for i, key, value in [(0, "ticks", 960), (3, "bpm", 96), (2, "num", 7)]:
            bad = copy.deepcopy(doc)
            bad["bars"][i][key] = value
            self.pair("wrong-" + key, doc, bad, [(f"bar-{i+1}", key, f"{i+1}+0")])
        bad = copy.deepcopy(doc)
        bad["bars"][2]["den"] = 3
        with self.assertRaisesRegex(ValueError, "小节 3"):
            validate(bad)

    def test_A04_A12_sustain_bass_and_actual_picks(self):
        doc = sample("A")
        self.assertEqual(attacks(doc, "bed", 3840, 11520), [(3840, 7680, n) for n in (45, 52, 57)])
        self.assertEqual(attacks(doc, "bass", 3840, 11520),
                         [(3840 + i * 480, 480, 33 if i < 8 else 36) for i in range(16)])
        self.assertEqual(attacks(doc, "bed", 11520, 15360),
                         [(11520, 1920, 52), (11520, 1920, 57), (11520, 3840, 45),
                          (13440, 1920, 52), (13440, 1920, 57)])
        self.assertEqual(attacks(doc, "bed", 15360, 17280),
                         [(15360, 480, 55), (15840, 480, 55), (16320, 480, 55)])
        for name, ids, d in [("bass-repick", [106], 480), ("chord-repick", [106, 107, 108], 480),
                             ("barline-repick", [106], 3840)]:
            bad = copy.deepcopy(doc)
            for number in ids:
                e = note(bad, f"A-{number}")
                e["d"] = d
                for at in range(3840+d, 11520, d):
                    bad["events"].append(dict(e, t=at, id=f"pick-{number}-{at}"))
            validate(bad)
            self.pair(name, doc, bad, [("A-106", "d", "2+0"), ("pick-106-7680", "added", "3+0")])
        bad = copy.deepcopy(doc)
        note(bad, "A-114")["d"] = 1440
        bad["events"] = [e for e in bad["events"] if e["id"] not in ("A-115", "A-116")]
        self.pair("lost-picks", doc, bad, [("A-115", "removed", "5+480"), ("A-116", "removed", "5+960")])

    def test_A12_curve_arrival_hold_release_and_unchanged_section(self):
        doc = sample("A")
        self.assertEqual(note(doc, "A-028")["bend"], [[0, 0], [0.125, 2], [1, 2]])
        self.assertEqual(note(doc, "A-077")["bend"], [[0, 0], [0.75, 2], [1, 2]])
        for event, pos in [("A-028", "2+0"), ("A-077", "4+0")]:
            bad = copy.deepcopy(doc)
            note(bad, event)["bend"][1][0] = 0.875
            self.pair("late-" + event, doc, bad, [(event, "bend", pos)])
        e = note(doc, "A-028")
        e["bend"] = [[0, 0], [0.1, 0], [0.25, 2], [0.75, 2], [1, 0]]
        validate(doc)
        dump(self.out / "release-control.json", doc)
        bad = read(self.out / "release-control.json")
        self.assertEqual(note(bad, "A-028")["bend"], e["bend"])
        note(bad, "A-028")["bend"][-1][1] = 2
        self.pair("lost-release", doc, bad, [("A-028", "bend", "2+0")])

    def test_A12_vowel_rearticulation_and_timing(self):
        doc = sample("B")
        self.assertEqual(note(doc, "B-001")["attack"], 0.085)
        self.assertEqual(note(doc, "B-002")["targets"], [[0, 66], [960, 69]])
        self.assertEqual((note(doc, "B-003")["n"], note(doc, "B-003")["lyric"]), (69, "na"))
        bad = copy.deepcopy(doc)
        e = note(bad, "B-002")
        e.pop("targets")
        e["d"] = 960
        bad["events"].append(dict(e, id="false-head", lyric="i", n=69, t=1440, d=480))
        self.pair("false-head", doc, bad, [("B-002", "targets", "2+0"), ("false-head", "added", "2+960")])
        bad = copy.deepcopy(doc)
        note(bad, "B-003")["lyric"] = "a"
        self.pair("lost-consonant", doc, bad, [("B-003", "lyric", "2+1440")])
        for part, shift, first, pos in [("voice", -120, "B-001", "1+0"), ("back", 2880, "B-005", "2+0")]:
            bad = copy.deepcopy(doc)
            for e in bad["events"]:
                if e["track"] == part:
                    e["t"] += shift
            self.pair("shift-" + part, doc, bad, [(first, "t", pos)])

    def test_A04_A12_layers_unison_and_silence(self):
        doc = sample("B")
        self.assertEqual(attacks(doc, "back"), [(480, 1440, 62), (1920, 480, 66)])
        self.assertIn((6240, 320, 66), attacks(doc, "lead"))
        self.assertIn((6240, 3840, 66), attacks(doc, "keys"))
        bad = copy.deepcopy(doc)
        bad["events"].remove(note(bad, "B-043"))
        self.pair("lost-unison", doc, bad, [("B-043", "removed", "4+0")])
        for name, interval in [("harmonic", 12), ("third", 4)]:
            bad = copy.deepcopy(doc)
            bad["tracks"].append(dict(doc["tracks"][0], id=name))
            for e in doc["events"]:
                if e["track"] == "voice":
                    extra = dict(e, track=name, id=name + e["id"], n=e["n"] + interval)
                    if "targets" in extra:
                        extra["targets"] = [[q, n + interval] for q, n in e["targets"]]
                    bad["events"].append(extra)
            validate(bad)
            self.pair(name, doc, bad, [(name + "B-018", "added", "3+0")])

    def test_A12_dynamics_fill_and_ending(self):
        doc = sample("A")
        self.assertEqual([(note(doc, i)["n"], note(doc, i)["v"]) for i in ("A-004", "A-005")],
                         [(38, 25), (38, 78)])
        self.assertEqual([n for _, _, n in attacks(doc, "voice")], [64, 67, 69, 67, 64, 62, 60, 60])
        bad = copy.deepcopy(doc)
        for e in bad["events"]:
            if e["track"] == "kit":
                e["v"] = 78
        self.pair("flat-drums", doc, bad, [("A-004", "v", "1+2160")])
        bad = copy.deepcopy(doc)
        for i, n in enumerate([64, 67, 69, 67]):
            note(bad, f"A-{100+i}")["n"] = n
        self.pair("same-tail", doc, bad, [("A-103", "n", "5+2880")])
        # Deliberate variant of the final hit, then erase just this exception.
        note(doc, "A-099")["n"] = 48
        dump(self.out / "fill-control.json", doc)
        bad = copy.deepcopy(doc)
        note(bad, "A-099")["n"] = 42
        self.pair("same-fill", doc, bad, [("A-099", "n", "5+3360")])

    def test_A05_playability(self):
        for k in ("A", "B"):
            self.assertEqual(issues(sample(k)), [])
        cases = []
        doc = sample("A")
        note(doc, "A-029").update(fret=19, n=83, gate=1)
        cases.append(("shift", "A-030", doc))
        doc = sample("A")
        note(doc, "A-108").update(fret=18, n=73)
        cases.append(("stretch", "A-108", doc))
        doc = sample("A")
        for n in (38, 49):
            doc["events"].append(dict(note(doc, "A-001"), id="hit" + str(n), n=n))
        cases.append(("drum-hands", "A-001", doc))
        doc = sample("B")
        note(doc, "B-002")["breathAfter"] = 0.25
        cases.append(("breath", "B-003", doc))
        doc = sample("B")
        doc["tracks"][-1]["player"] = "voice"
        cases.append(("voice-overlap", "B-005", doc))
        doc = sample("B")
        doc["tracks"][1].update(player="voice", switchSeconds=1.0)
        cases.append(("switch", "B-032", doc))
        for code, event_id, doc in cases:
            with self.subTest(code=code):
                flags = issues(doc)
                dump(self.out / (code + ".json"), dict(doc=doc, issues=flags))
                self.assertIn((code, event_id), [(f["code"], f["id"]) for f in flags])
                self.assertTrue(all("pos" in f and "track" in f for f in flags))
        doc["tracks"][1]["switchSeconds"] = 0.02
        self.assertEqual(issues(doc), [])


if __name__ == "__main__":
    unittest.main()
