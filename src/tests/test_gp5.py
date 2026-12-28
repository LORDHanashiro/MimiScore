"""Independent GPIF mutations of a short original study, with no native app."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
import zipfile

GP = Path(__file__).resolve().parents[1] / "skills/band-transcription/scripts/band/gp.cjs"
CONTENT = "Content/score.gpif"


def study():
    tracks = [
        dict(id="line", kind="guitar", name="Line", program=27, tuning=[40, 45, 50, 55, 59, 64]),
        dict(id="chord", kind="keys", name="Piano", program=0),
        dict(id="kit", kind="drums", name="Kit", program=0),
    ]

    def note(track, name, start, pitch, **kw):
        return dict(track=track, source=track, id=name, t=start, d=960, n=pitch, v=82, gate=.9, **kw)

    return dict(schema="bt/1", ppq=960, title="Sound check", artist="BandTranscriber",
                edition="Study", transcriber="Tests", key=0, offset=0, tracks=tracks,
                bars=[dict(num=3, den=4, ticks=2880, bpm=100, label="A <Repeat/>"),
                      dict(num=3, den=4, ticks=2880, bpm=120)],
                events=[note("line", "rise", 0, 66, string=1, fret=2),
                        note("line", "land", 2880, 67, string=1, fret=3),
                        note("chord", "high", 0, 60), note("chord", "low", 0, 48),
                        note("kit", "beat", 2880, 38)])


class GPPlayback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if base := os.environ.get("BT_TEST_OUTPUT"):
            cls.out = Path(base) / cls.__name__
            cls.out.mkdir(parents=True)
        else:
            tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
            cls.addClassCleanup(tmp.cleanup)
            cls.out = Path(tmp.name)
        cls.source = cls.out / "study.json"
        cls.original = cls.out / "study.gp"
        cls.node = os.environ.get("BT_NODE", "node")
        with cls.source.open("x", encoding="utf8") as f:
            json.dump(study(), f)
        subprocess.run([cls.node, GP, cls.source, cls.original, cls.out / "export.json"],
                       check=True, stdout=subprocess.PIPE, timeout=60)
        with zipfile.ZipFile(cls.original) as z:
            cls.xml = z.read(CONTENT).decode("utf8")

    def check(self, name, edits=(), *, error=None, warning=None):
        gp = self.out / (name + ".gp")
        report = self.out / (name + ".json")
        text = self.xml
        for old, new in edits:
            self.assertIn(old, text)
            text = text.replace(old, new, 1)
        with zipfile.ZipFile(self.original) as src, zipfile.ZipFile(gp, "x", zipfile.ZIP_DEFLATED) as dst:
            for member in src.namelist():
                dst.writestr(member, text.encode("utf8") if member == CONTENT else src.read(member))
        before = (self.source.read_bytes(), gp.read_bytes())
        p = subprocess.run([self.node, GP, self.source, gp, report, "--verify"], capture_output=True, timeout=60)
        self.assertEqual(before, (self.source.read_bytes(), gp.read_bytes()))
        self.assertEqual(p.returncode, int(bool(error)), p.stderr.decode("utf8", "replace"))
        result = json.loads(report.read_bytes())
        self.assertEqual(result["ok"], not error)
        self.assertEqual(result["status"]["gp8Native"], "not tested")
        if error:
            self.assertRegex(result["error"], error)
            return
        self.assertEqual(result["status"]["rawGpif"], "passed")
        self.assertEqual(result["status"]["alphaTabRoundTrip"], "passed")
        self.assertEqual(result["warnings"], result["gpif"]["warnings"])
        if warning:
            self.assertRegex(" ".join(result["warnings"]), warning)
        else:
            self.assertFalse(result["warnings"])
        return result["gpif"]

    def test_playback_order_and_tempo(self):
        self.assertEqual(self.check("control")["notes"], 5)
        for key, markup in [
            ("Repeat", '<Repeat start="true" end="false" count="0"/>'),
            ("AlternateEndings", "<AlternateEndings>1</AlternateEndings>"),
            ("Directions", "<Directions><Jump>DaCapo</Jump></Directions>"),
            ("TripletFeel", "<TripletFeel>Triplet8th</TripletFeel>"),
        ]:
            with self.subTest(key=key):
                self.check(key, [("</MasterBar>", markup + "</MasterBar>")], error=r"m\.1 .*" + key)
        self.check("simile", [("</Bar><Bar id=", "<SimileMark>Simple</SimileMark></Bar><Bar id=")],
                   error=r"line m\.1 .*SimileMark")
        self.check("ramp", [("<Linear>false", "<Linear>true")], error=r"m\.1 .*linear tempo")
        self.check("port", [("<Port>1", "<Port>2")], error=r"line .*MIDI port")

    def test_redundant_pitch_fields_and_enharmonics(self):
        fs = "<Step>F</Step><Accidental>#</Accidental>"
        gb = "<Step>G</Step><Accidental>b</Accidental>"
        self.check("enharmonic", [(fs, gb), (fs, gb),
                                  ("<Step>C</Step><Accidental></Accidental><Octave>5",
                                   "<Step>B</Step><Accidental>#</Accidental><Octave>4")])
        for key, octave in (("ConcertPitch", 5), ("TransposedPitch", 6)):
            with self.subTest(key=key):
                self.check(key, [(fs + f"<Octave>{octave}", fs + f"<Octave>{octave - 1}")],
                           error=r"line m\.1 .*rise " + key)
        self.check("accidental", [(fs, fs.replace("#", "b"))], error="rise ConcertPitch")
        pitch = re.search(r'<Property name="ConcertPitch">.*?</Property>', self.xml)[0]
        self.check("missing-pitch", [(pitch, "")], error="rise ConcertPitch missing")
        self.check("ambiguous-pitch", [(pitch, pitch * 2)], error="duplicate ConcertPitch")
        self.check("clef-shift", [("</Clef>", "</Clef><Ottavia>8vb</Ottavia>")], error="unexpected clef Ottavia")
        self.check("beat-shift", [("</Dynamic>", "</Dynamic><Ottavia>8va</Ottavia>")], error="unexpected beat Ottavia")
        self.check("partial", [('<Property name="PartialCapoFret"><Fret>0',
                                '<Property name="PartialCapoFret"><Fret>2')], error="line .*PartialCapoFret")

    def test_sound_timeline_and_named_library(self):
        sound = re.search(r"<Sound>.*?</Sound>", self.xml)[0]
        automation = re.search(r"<Automation><Type>Sound</Type>.*?</Automation>", self.xml)[0]
        later = automation.replace("<Bar>0", "<Bar>1")
        new = sound.replace("Track_0_Initial", "Next").replace("Midi/27", "Midi/42").replace("Program>27", "Program>42")
        switch = later.replace("Track_0_Initial", "Next").replace("Midi/27", "Midi/42")
        self.check("change", [(sound, sound + new), (automation, automation + switch)],
                   error=r"line GPIF m\.2 Sound program")
        self.check("dangling", [(automation, automation + switch)], error=r"line GPIF m\.2 unresolved Sound")
        self.check("late", [(automation, later)], error=r"m\.2 initial Sound position")
        self.check("absent", [(automation, "")], error="missing initial Sound")
        self.check("bank", [("<MSB>0", "<MSB>1")], error="Sound program/MSB")
        self.check("duplicate", [(sound, sound * 2)], error="duplicate Sound")
        self.check("repeat-same", [(automation, automation + later)])
        # GP8 can store an ordinary XML path alongside a CDATA reference.
        named = "<Path>Studio/One &amp; Two</Path>"
        self.check("library", [("<Path><![CDATA[Midi/27]]></Path>", named),
                               ("<Value><![CDATA[Midi/27;", "<Value><![CDATA[Studio/One & Two;")])

    def test_advisory_host_overrides(self):
        for key, old, new in [
            ("PlaybackState", "Default", "Mute"), ("PlaybackState", "Default", "Solo"),
            ("AudioEngineState", "MIDI", "RSE"), ("ForcedSound", "-1", "0"),
        ]:
            with self.subTest(key=key, value=new):
                self.check("override-" + new, [(f"<{key}>{old}", f"<{key}>{new}")],
                           warning=f"line GPIF {key} .*{new}")
        templates = re.findall(r"<InstrumentSet>.*?</InstrumentSet>", self.xml)
        self.check("template", [(templates[0], templates[1])], warning=r"line GPIF InstrumentSet .*acousticPiano")


if __name__ == "__main__":
    unittest.main()
