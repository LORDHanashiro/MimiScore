"""Offline single-source intake. The fake executable is inert and never run."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/band-transcription/scripts"
sys.path.insert(0, str(SCRIPTS))
from band.fetch import fetch
from band.model import read, sha


class Fetch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = os.environ.get("BT_TEST_OUTPUT")
        if root:
            cls.out = Path(root).absolute() / cls.__name__
            cls.out.mkdir(parents=True)
        else:
            tmp = tempfile.TemporaryDirectory(prefix="bt-fetch-", dir=Path.cwd())
            cls.addClassCleanup(tmp.cleanup)
            cls.out = Path(tmp.name)
        cls.tool = cls.out / "yt-dlp.exe"
        cls.tool.write_bytes(b"inert mock")
        cls.youtube = "https://www.youtube.com/watch?v=0123456789_"
        cls.bili = "https://www.bilibili.com/video/BV0123456789/"

    def test_clean_url_and_manifest(self):
        for name, url, expected, key in [
                ("YouTube", self.youtube + "&list=unneeded&t=30#extra", self.youtube, "0123456789_"),
                ("短链", "https://youtu.be/0123456789_?si=unneeded", self.youtube, "0123456789_"),
                ("BV", self.bili + "?share=unneeded", self.bili, "BV0123456789")]:
            folder = self.out / name
            with self.subTest(name=name):
                def simulate(cmd, **kw):
                    self.assertEqual(cmd[0], str(self.tool))
                    self.assertEqual(cmd[-2:], ["--", expected])
                    self.assertNotIn("unneeded", repr(cmd))
                    self.assertNotIn("SECRET_FOR_TEST", kw["env"])
                    self.assertEqual(Path(kw["env"]["TEMP"]), folder / "tmp")
                    self.assertEqual(kw["cwd"], folder)
                    self.assertFalse(kw.get("shell"))
                    self.assertTrue((folder / "source.json").is_file())
                    for flag in ("--no-plugin-dirs", "--ignore-config", "--no-playlist",
                                 "--no-overwrites", "--no-cache-dir", "--no-exec", "--no-cookies",
                                 "--no-cookies-from-browser", "--no-remote-components", "--no-js-runtimes"):
                        self.assertIn(flag, cmd)
                    self.assertIn("id = " + key, cmd[cmd.index("--match-filters") + 1])
                    (folder / "source.m4a").write_bytes(b"synthetic")
                    meta = dict(id=key, ext="m4a", duration=20, title="Practice",
                                uploader="Mock", private_url="unneeded")
                    if name != "BV":
                        meta["availability"] = "public"
                    return subprocess.CompletedProcess(cmd, 0, json.dumps(meta).encode())

                with patch.dict(os.environ, {"SECRET_FOR_TEST": "unneeded"}), \
                        patch("band.fetch.subprocess.run", side_effect=simulate) as run:
                    result = fetch(url, folder, self.tool)
                    with self.assertRaises(ValueError):
                        fetch(url, folder, self.tool)
                    run.assert_called_once()
                self.assertEqual(read(folder / "result.json"), result)
                self.assertEqual(result["sha256"], sha(folder / result["audio"]))
                self.assertEqual(result["tool_sha256"], sha(self.tool))
                self.assertEqual(result["url"], expected)
                self.assertEqual(result["status"], "downloaded")
                self.assertNotIn("unneeded", repr(result) + repr(read(folder / "source.json")))

    def test_invalid_source_or_tool(self):
        folder = self.out / "invalid"
        with patch("band.fetch.subprocess.run") as run:
            for url in ("file:///video", "https://www.youtube.com@invalid.test/watch?v=0123456789_",
                        "https://youtu.be.example/0123456789_", self.youtube + "&v=abcdefghijk",
                        "https://www.youtube.com/playlist?list=abcd", self.bili + "?p=2",
                        "https://www.bilibili.com/video/BV123", "https://youtu.be/0123456789_/x",
                        "http://youtu.be/0123456789_"):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    fetch(url, folder, self.tool)
            for path in (Path("yt-dlp.exe"), self.out / "unknown.exe"):
                with self.assertRaises(ValueError):
                    fetch(self.youtube, folder, path)
            run.assert_not_called()
        self.assertFalse(folder.exists())

    def test_failure_records_no_raw_log(self):
        for index, response in enumerate([
                subprocess.CompletedProcess([], 1, b"tracking"),
                subprocess.CompletedProcess([], 0, b""),
                subprocess.CompletedProcess([], 0, b'{"id":"wrong"}'),
                subprocess.CompletedProcess([], 0, b'{"id":"0123456789_", "availability":"private"}'),
                subprocess.TimeoutExpired(["command"], 1),
                OSError("tracking")]):
            folder = self.out / f"failed{index}"
            with self.subTest(index=index):
                def fail(cmd, **kwargs):
                    (folder / "source.m4a.part").write_bytes(b"fragment")
                    if isinstance(response, Exception):
                        raise response
                    return response

                with patch("band.fetch.subprocess.run", side_effect=fail), self.assertRaises(ValueError):
                    fetch(self.youtube + "&id=tracking", folder, self.tool)
                self.assertTrue((folder / "source.m4a.part").is_file())
                self.assertEqual(read(folder / "result.json")["status"], "failed")
                for file in folder.glob("*.json"):
                    self.assertNotIn("tracking", file.read_text(encoding="utf8"))
