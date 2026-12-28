"""On-disk PCM checks. The synthetic controls do not evaluate musical accuracy."""
import os
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/band-transcription/scripts"))
from band.fixtures import sample
from band.model import dump, hashobj, read, sha, validate
from band.render import render


# Independent score times in seconds. The render includes a 1.25 s tail.
RATE = 44100
LSB = 2 ** -23
FRAMES = {"A": 511560, "B": 438716}
FIRST = {
    "A": dict(voice=4.35, lead=2.35, bed=2.35, bass=2.35, kit=0.35, keys=4.35),
    "B": dict(voice=0.35, lead=4.4125, bed=0.6625, bass=0.6625, kit=0.6625,
              keys=1.6, back=0.6625),
}


def read_pcm(path, frames):
    info = sf.info(path)
    if (info.frames, info.channels, info.samplerate, info.subtype) != (frames, 2, RATE, "PCM_24"):
        raise ValueError(f"{path.name} format/length")
    data = sf.read(path, dtype="float64")[0]
    if np.max(np.abs(data)) >= 1 - LSB:
        raise ValueError(f"{path.name} clipping")
    return data


def check_mix(folder, key):
    """Reread the actual stems. A single signed PCM24 conversion costs at most one LSB."""
    mix = read_pcm(folder / "mix.wav", FRAMES[key])
    rebuilt = np.zeros_like(mix)
    peaks = {}
    for part, expected in FIRST[key].items():
        stem = read_pcm(folder / (part + ".wav"), FRAMES[key])
        frames = np.flatnonzero(np.max(np.abs(stem), axis=1) > 2 * LSB)
        if not len(frames):
            raise ValueError(part + " silent")
        if abs(int(frames[0]) - round(expected * RATE)) > 2:
            raise ValueError(part + " onset")
        peaks[part] = float(np.max(np.abs(stem)))
        rebuilt += stem
    residual = np.abs(mix - rebuilt)
    worst = float(residual.max())
    # One LSB per track and mix, plus two LSB for float32 summation and gain.
    if worst > (len(peaks) + 3) * LSB:
        frame = int(np.unravel_index(np.argmax(residual), residual.shape)[0])
        raise ValueError(f"stem sum at frame {frame}")
    return dict(frames=len(mix), peaks=peaks, error=worst, errorLSB=worst / LSB,
                hashes={p.name: sha(p) for p in sorted(folder.glob("*.wav"))})


def signal(folder, part, start=0, end=None):
    return sf.read(folder / (part + ".wav"), start=round(start * RATE),
                   stop=round(end * RATE) if end is not None else None)[0][:, 0]


def rms(data):
    return float(np.sqrt(np.mean(data ** 2)))


def fundamental(folder, start):
    wave = signal(folder, "lead", start, start + .125)
    power = abs(np.fft.rfft(wave * np.hanning(len(wave)), n=RATE))
    return int(np.argmax(power[400:550])) + 400


class Audio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = os.environ.get("BT_TEST_OUTPUT")
        if base:
            cls.out = Path(base) / cls.__name__
            cls.out.mkdir(parents=True)
        else:
            tmp = tempfile.TemporaryDirectory(prefix="bt-audio-", dir=Path.cwd())
            cls.addClassCleanup(tmp.cleanup)
            cls.out = Path(tmp.name)
        for key in ("A", "B"):
            cls.take(key, sample(key), key)

    @classmethod
    def take(cls, label, doc, key, plain=False):
        before = validate(doc)["sha"]
        folder = cls.out / label
        dump(cls.out / (label + "-input.json"), doc)
        rendered = render(doc, folder, plain)
        if hashobj(doc) != before:
            raise AssertionError("render mutated the master")
        dump(cls.out / (label + ".json"), dict(rendered=rendered, onDisk=check_mix(folder, key)))
        return folder

    def test_A05_muting_only_the_answer(self):
        doc = sample("B")
        doc["events"] = [e for e in doc["events"] if e["source"] != "answer"]
        muted = self.take("no-answer", doc, "B")
        full = self.out / "B"
        boundary = 6.55535714285714
        self.assertGreater(rms(signal(full, "lead", boundary)), .01)
        self.assertEqual(rms(signal(muted, "lead", boundary)), 0.0)
        # Compare after compensating for the normalizer. No bleed into other players.
        def restored(folder, part):
            gain = read(folder.with_suffix(".json"))["rendered"]["gain"]
            return signal(folder, part) / gain
        for k in FIRST["B"]:
            actual, expected = restored(muted, k), restored(full, k)
            if k == "lead":
                expected[round(boundary * RATE):] = 0.0
            self.assertLess(float(abs(actual - expected).max()), 1e-5, k)

    def test_A05_microtiming_off_and_alternate_timbre(self):
        doc = sample("B")
        plain = self.take("plain", doc, "B", plain=True)
        # The singer's vibrato disappears, but the same syllable still reaches A4.
        for path in [self.out / "B", plain]:
            vowel = signal(path, "voice", 1.32, 1.51)
            peak = np.argmax(abs(np.fft.rfft(vowel * np.hanning(len(vowel)), n=RATE)))
            self.assertLessEqual(abs(int(peak) - 440), 3)
        delta = signal(self.out / "B", "voice") - signal(plain, "voice")
        self.assertGreater(rms(delta), .001)
        dry_doc = sample("A")
        dry_doc["tracks"][1]["program"] = 27
        dry = self.take("clean", dry_doc, "A")
        ref = self.out / "A"
        self.assertGreater(rms(signal(ref, "lead") - signal(dry, "lead")), .001)
        for path in [ref, dry]:
            self.assertLessEqual(abs(fundamental(path, 2.60) - 494), 3)
            self.assertLess(fundamental(path, 6.60), 477)
            self.assertLessEqual(abs(fundamental(path, 7.12) - 494), 3)

    def test_A12_waveform_controls(self):
        ref = self.out / "A"
        doc = sample("A")
        e = next(e for e in doc["events"] if e["id"] == "A-028")
        e["bend"][1][0] = .75
        late = self.take("late-bend", doc, "A")
        self.assertLess(fundamental(late, 2.60), fundamental(ref, 2.60) - 15)
        self.assertLessEqual(abs(fundamental(late, 3.12) - 494), 3)
        doc = sample("A")
        for e in list(doc["events"]):
            if e["id"] in ("A-106", "A-107", "A-108"):
                e["d"] = 3840
                doc["events"].append(dict(e, id=e["id"] + "-extra", t=7680))
        split = self.take("false-repick", doc, "A")
        self.assertGreater(rms(signal(split, "bed", 4.41, 4.55)), 1.5 * rms(signal(ref, "bed", 4.41, 4.55)))
        doc = sample("A")
        doc["events"] = [e for e in doc["events"] if e["id"] not in ("A-115", "A-116")]
        next(e for e in doc["events"] if e["id"] == "A-114")["d"] = 1440
        merged = self.take("lost-picks", doc, "A")
        for t in (8.61, 8.86):
            self.assertLess(rms(signal(merged, "bed", t, t + .08)), rms(signal(ref, "bed", t, t + .08)) / 5)
        dump(self.out / "measurements.json", dict(
            leadHz={p.name: [fundamental(p, t) for t in (2.60, 3.12)] for p in (ref, late)},
            chordRms={p.name: rms(signal(p, "bed", 4.41, 4.55)) for p in (ref, split)},
            picksRms={p.name: [rms(signal(p, "bed", t, t+.08)) for t in (8.61, 8.86)] for p in (ref, merged)}))

    def test_A12_bad_pcm_copies(self):
        # Split off one file per test, preserving all untouched PCM exactly.
        original = self.out / "A"
        check_mix(original, "A")
        for name, error in [("trim", "length"), ("clip", "clipping"), ("mute", "silent"),
                            ("delay", "onset"), ("bleed", "stem sum")]:
            with self.subTest(name=name):
                stem = read_pcm(original / "lead.wav", FRAMES["A"])
                if name == "trim":
                    stem = stem[:-1]
                elif name == "clip":
                    stem[150000] = 1.0
                elif name == "mute":
                    stem.fill(0)
                elif name == "delay":
                    stem = np.roll(stem, 480, axis=0)
                else:
                    stem[150000] += 0.01
                with tempfile.TemporaryDirectory(prefix=name, dir=self.out) as path:
                    folder = Path(path)
                    for f in original.glob("*.wav"):
                        if f.name != "lead.wav":
                            (folder / f.name).write_bytes(f.read_bytes())
                    sf.write(folder / "lead.wav", stem, RATE, subtype="PCM_24")
                    with self.assertRaisesRegex(ValueError, error) as caught:
                        check_mix(folder, "A")
                    (self.out / (name + "-lead.wav")).write_bytes((folder / "lead.wav").read_bytes())
                    dump(self.out / (name + "-fault.json"), dict(file="lead.wav", expected=error,
                         actual=str(caught.exception), sha256=sha(folder / "lead.wav")))


if __name__ == "__main__":
    unittest.main()
