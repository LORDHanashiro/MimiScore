"""Self-contained MusicXML readback, rhythm and optional native import tests."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/band-transcription/scripts"))
from band.model import validate
from band.notation_xml import verify_xml, write_xml


def event(name, track, t, d, n, **extra):
    return dict(id=name, source="study", track=track, t=t, d=d, n=n, v=84, gate=.96, **extra)


def study():
    return dict(schema="bt/1", title="Daybreak", artist="Study", edition="1", transcriber="Study",
                ppq=960, offset=0, key=1,
                bars=[dict(num=3, den=4, ticks=2880, bpm=85), dict(num=2, den=4, ticks=1920, bpm=117.5)],
                tracks=[dict(id="song", kind="voice", name="Singer", program=54),
                        dict(id="low", kind="bass", name="Low", tuning=[26, 33, 38, 43], program=33),
                        dict(id="kit", kind="drums", name="Kit", program=0),
                        dict(id="piano", kind="keys", name="Piano", program=1)],
                events=[event("word", "song", 0, 1920, 67, staccato=True, lyric="Go"),
                        event("long", "song", 1920, 1440, 71, lyric="to"),
                        event("line", "song", 3360, 1440, 69, lyric="day", targets=[[0, 69], [480, 67]]),
                        event("muted", "low", 0, 480, 40, string=2, fret=2, palmMute=True, legatoToNext=True),
                        event("high", "low", 480, 480, 43, string=2, fret=5, palmMute=True),
                        event("fill", "low", 960, 960, 33, string=3, fret=0, slide="down"),
                        event("ghost", "low", 1920, 960, 40, string=2, fret=2, dead=True),
                        event("hat", "kit", 0, 480, 46), event("pedal", "kit", 0, 960, 36),
                        event("root", "piano", 0, 960, 55, hand="R"), event("top", "piano", 0, 960, 62),
                        event("cross", "piano", 0, 960, 67, hand="L")])


def rhythm(lengths):
    doc = study()
    doc["tracks"] = doc["tracks"][:1]
    doc["bars"] = doc["bars"][:1]
    doc["events"] = []
    pos = 0
    for i, length in enumerate(lengths):
        if length > 0:
            doc["events"].append(event(f"hit{i}", "song", pos, length, 62 + i))
        pos += abs(length)
    return doc


class XmlFive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def save(self, doc, name="positive"):
        validate(doc)
        xml = self.out / (name + ".musicxml")
        write_xml(doc, xml, doc["tracks"], 7)
        self.assertEqual(verify_xml(doc, xml)["events"], len(doc["events"]))
        return xml

    def reject(self, doc, tree, reason):
        path = self.out / "edited.musicxml"
        tree.write(path, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, reason):
            verify_xml(doc, path)

    def test_semantic_faults_one_at_a_time(self):
        doc = study()
        src = self.save(doc)
        tree = ET.parse(src)
        self.assertEqual([m.get("tempo") for m in tree.findall(".//sound")], ["85", "117.5"])
        self.assertEqual([n.text for n in tree.findall("part[1]/measure/note/duration")],
                         ["1920", "960", "480", "480", "960"])
        voice = "part[1]/measure[1]/"
        later = "part[1]/measure[2]/"
        bass = "part[2]/measure[1]/"
        kit = "part[3]/measure[1]/"
        keys = "part[4]/measure[1]/"
        # An edit targets exactly one fresh copy. @ sets an attribute, + inserts
        # an XML child, and - removes the selected child.
        cases = [
            (voice + "note[1]/duration", "960", "符值"),
            (voice + "note[2]", "@id=E6c6f6e67_1_1440", "起音"),
            (voice + "note[1]/pitch/step", "F", "音高"),
            (keys + "note[2]", "-", "缺少谱音"),
            (keys + "note[4]/staff", "1", "分手"),
            (keys + "backup/duration", "960", "回到小节线"),
            (later + "note[1]/tie", "-", "延音"),
            (later + "note[1]/notations/tied", "-", "延音"),
            (bass + "attributes/transpose/octave-change", "0", "移调"),
            (voice + "note[1]/notations/articulations/staccato", "-", "断音"),
            (bass + "note[5]/notations/technical/hammer-on", "-", "击勾弦"),
            (bass + "note[5]/notations/technical/hammer-on", "P", "击勾弦"),
            (bass + "note[3]/notations/articulations/falloff", "-", "falloff"),
            (bass + "note[4]/notehead", "-", "死音"),
            (bass + "note[5]/notations/technical/fret", "6", "弦品"),
            (later + "note[2]/lyric/text", "go", "字头"),
            (voice[:-1], "+<forward><duration>480</duration></forward>", "forward"),
            (voice + "note[1]", "@attack=480", "attack"),
            (voice + "note[1]", "@release=-480", "release"),
            (later + "attributes", "+<divisions>480</divisions>", "时基"),
            (later + "attributes", "+<transpose><chromatic>1</chromatic></transpose>", "移调"),
            (bass + "attributes/transpose", "@number=2", "谱表"),
            (later + "note[1]/voice", "3", "声部"),
            (kit + "note[4]/voice", "1", "声部"),
            (kit + "note[4]/stem", "up", "符干"),
            (kit + "note[4]/unpitched/display-step", "A", "谱位"),
            (kit + "note[1]/notehead", "x", "符头"),
            (voice + "note[1]", "@dynamics=0", "力度"),
            (later + "note[2]/notations/slur", "-", "连线"),
            (later + "note[2]/lyric/extend", "-", "延长"),
            (bass + "direction[2]/direction-type[1]", "-", "闷音"),
            (bass + "direction[3]/offset", "480", "奏法"),
            (bass + "attributes/staff-details/staff-tuning[1]", "@line=2", "线号"),
            (later + "note[1]/notations", "+<articulations><accent/></articulations>", "accent"),
            (later + "direction/direction-type/metronome/per-minute", "120", "速度"),
            (later + "direction/direction-type/metronome/beat-unit", "eighth", "速度"),
            (later + "direction/sound", "@tempo=85", "速度"),
            (voice + "note[1]", "@print-object=no", "隐藏"),
            ("part-list/score-part[2]/midi-instrument/midi-channel", "7", "通道"),
            ("part-list/score-part[2]/midi-instrument/midi-program", "7", "音色"),
            ("part[1]", "@id=P2", "绑定"),
        ]
        for path, change, why in cases:
            with self.subTest(path=path, change=change):
                tree = ET.parse(src)
                item = tree.find(path)
                self.assertIsNotNone(item)
                if change.startswith("@"):
                    item.set(*change[1:].split("="))
                elif change.startswith("+"):
                    item.insert(1, ET.fromstring(change[1:]))
                elif change == "-":
                    tree.find(path.rsplit("/", 1)[0]).remove(item)
                else:
                    item.text = change
                self.reject(doc, tree, why)
        tree = ET.parse(src)
        measure = tree.find(keys[:-1])
        member = measure.find("note[2]")
        measure.insert(list(measure).index(member), member)
        self.reject(doc, tree, "多余谱音")
        # The second measure remains internally coherent. Only the cross-bar
        # tie can reveal the unexpected voice change.
        tree = ET.parse(src)
        for node in tree.findall(later + "note/voice"):
            node.text = "2"
        for slur in tree.findall(later + "note/notations/slur"):
            slur.set("number", "2")
        self.reject(doc, tree, "换声部")

    def test_mixed_triplets_and_rests(self):
        for i, (lengths, expected) in enumerate([
                ([320, 640, 320, 640, 960], [(0, 960), (960, 1920)]),
                ([640, 320, 320, 320, 320, 960], [(0, 960), (960, 1920)]),
                ([640, 640, 640, 960], [(0, 1920)]),
                ([240, 320, 640, 720, 960], [(240, 1200)]),
                ([-320, 640, 480, 160, -160, 160, 640, 320], [(0, 960), (1440, 1920), (1920, 2880)])]):
            with self.subTest(lengths=lengths):
                doc = rhythm(lengths)
                tree = ET.parse(self.save(doc, str(i)))
                pos, groups = 0, []
                for note in tree.findall(".//note"):
                    end = pos + int(note.findtext("duration"))
                    for mark in note.findall("notations/tuplet"):
                        if mark.get("type") == "start":
                            start = pos
                        else:
                            groups.append((start, end))
                    pos = end
                self.assertEqual(groups, expected)
                if not i:
                    # Keep all durations and the marker count, moving the inner
                    # boundary from the beat to the next note.
                    notes = tree.findall(".//note")
                    for j in (2, 1):
                        src = notes[j].find("notations")
                        mark = src.find("tuplet")
                        src.remove(mark)
                        notes[j+1].find("notations").insert(0, mark)
                    self.reject(doc, tree, "三连音组")
                    tree = ET.parse(self.out / "0.musicxml")
                tree.find(".//tuplet").set("type", "stop")
                self.reject(doc, tree, "三连音组")

    def test_only_vocals_have_multiple_targets(self):
        doc = study()
        control = self.save(doc)
        note = doc["events"][3]
        note["targets"] = [[0, 40], [240, 41]]
        bad = self.out / "multi.musicxml"
        with self.assertRaisesRegex(ValueError, "muted"):
            validate(doc)
        with self.assertRaisesRegex(ValueError, "muted"):
            write_xml(doc, bad, doc["tracks"], 7)
        self.assertFalse(bad.exists())
        with self.assertRaisesRegex(ValueError, "muted"):
            verify_xml(doc, control)

    @unittest.skipUnless(os.environ.get("BT_MUSESCORE"), "MuseScore is optional")
    def test_native_triplet_groups(self):
        from band.notation import _convert
        xml = self.save(rhythm([320, 640, 640, 320, 320, 320, 320]))
        native = xml.with_suffix(".mscz")
        _convert(os.environ["BT_MUSESCORE"], self.out, [(xml, [native])])
        with ZipFile(native) as arc:
            root = ET.fromstring(arc.read(next(f for f in arc.namelist() if f.endswith(".mscx"))))
        self.assertEqual([(g.findtext("actualNotes"), g.findtext("normalNotes"), g.findtext("baseNote"))
                          for g in root.findall(".//Tuplet")], [("3", "2", "eighth")] * 3)
        self.assertEqual([n.findtext("durationType") for n in root.findall(".//Chord")],
                         ["eighth", "quarter", "quarter", "eighth", "eighth", "eighth", "eighth"])


if __name__ == "__main__":
    unittest.main()
