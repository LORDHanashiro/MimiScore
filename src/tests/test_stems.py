"""Offline streaming and subprocess contract tests. No model or download required."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/band-transcription/scripts"))
from band import stems
from band.model import sha


class StemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if base := os.environ.get("BT_TEST_OUTPUT"):
            cls.root = Path(base) / cls.__name__
            cls.root.mkdir(parents=True)
        else:
            tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
            cls.addClassCleanup(tmp.cleanup)
            cls.root = Path(tmp.name)
        cls.python = Path(sys.executable).resolve()
        cls.weights = cls.root / "mock.pt"
        cls.weights.write_bytes(b"placeholder for mocked subprocess")

    def test_streaming_antiphase_partial_tail_and_hashes(self):
        # Three model calls. Non-periodic samples expose shifted or repeated frames.
        audio, out = self.root / "反相.wav", self.root / "four tracks"
        mono = np.random.default_rng(711).uniform(-.3, .3, 16 * stems.RATE + 37).astype("float32")
        x = np.column_stack((mono, -mono))
        sf.write(audio, x, stems.RATE, subtype="FLOAT")
        calls = []

        def predict(block):
            calls.append(len(block))
            return np.stack((block * .4, block * .3, block * .2, block * .1))

        def simulate(cmd, *, env, cwd, **kwargs):
            self.assertEqual(cmd[:5], [self.python, "-I", "-B", "-X", "utf8"])
            self.assertEqual(cmd[-4:], [audio.resolve(), cwd, self.weights.resolve(), "cpu"])
            self.assertEqual(env["CUDA_VISIBLE_DEVICES"], "-1")
            self.assertEqual(env["TORCH_FORCE_WEIGHTS_ONLY_LOAD"], "1")
            for key in ("TEMP", "TMPDIR", "TORCH_HOME", "XDG_CACHE_HOME", "CUDA_CACHE_PATH"):
                self.assertTrue(Path(env[key]).is_relative_to(out.resolve()))
            stems._split(audio, cwd, predict)
            return subprocess.CompletedProcess(cmd, 0, b'{"mock":true}', b"")

        with patch.object(stems.subprocess, "run", simulate):
            result = stems.separate(audio, out, self.python, self.weights)
        self.assertEqual(result, json.loads((out / "stems.json").read_bytes()))
        self.assertEqual(calls, [stems.BLOCK] * 3)
        self.assertEqual(result["sourceSha256"], sha(audio))
        self.assertEqual(result["weightsSha256"], sha(self.weights))
        self.assertEqual(result["pythonSha256"], sha(self.python))
        self.assertFalse(result["heard"])
        self.assertEqual(result["frames"], len(x))
        self.assertEqual(set(p.name for p in out.iterdir()), set(result["files"]) | {"stems.json"})
        for name, fraction in zip(("drums", "bass", "other", "vocals"), (.4, .3, .2, .1)):
            path = out / (name + ".wav")
            self.assertEqual(result["files"][path.name], sha(path))
            y, rate = sf.read(path, dtype="float32")
            self.assertEqual(rate, stems.RATE)
            np.testing.assert_allclose(y, x * fraction, atol=2e-7)
        with self.assertRaisesRegex(ValueError, "已存在"):
            stems.separate(audio, out, self.python, self.weights)

    def test_bad_input_device_and_worker(self):
        audio = self.root / "mix.wav"
        out = self.root / "failed"
        sf.write(audio, np.zeros(30), 16000)
        with patch.object(stems.subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, "双声道"):
                stems.separate(audio, out, self.python, self.weights)
            with self.assertRaisesRegex(ValueError, "设备"):
                stems.separate(audio, out, self.python, self.weights, "auto")
            self.assertFalse(out.exists())
            run.assert_not_called()
        sf.write(audio, np.ones((64, 2)) * .1, stems.RATE)
        bad = subprocess.CompletedProcess([], 1, b"", b"missing torch")
        with patch.object(stems.subprocess, "run", return_value=bad):
            with self.assertRaisesRegex(ValueError, "missing torch"):
                stems.separate(audio, out, self.python, self.weights)
        self.assertFalse(list(out.iterdir()))

    def test_invalid_signal_or_output(self):
        audio = self.root / "invalid.wav"
        for value, error in ((0., "静音"), (np.nan, "非有限")):
            sf.write(audio, np.full((500, 2), value), stems.RATE, subtype="FLOAT")
            with self.assertRaisesRegex(ValueError, error):
                stems._normalization(audio)
        x = np.zeros((500, 2))
        x[50] = .8
        sf.write(audio, x, stems.RATE)
        with tempfile.TemporaryDirectory(dir=self.root) as folder:
            with self.assertRaisesRegex(ValueError, "模型输出"):
                stems._split(audio, Path(folder), lambda data: data[None, :, :])


if __name__ == "__main__":
    unittest.main()
