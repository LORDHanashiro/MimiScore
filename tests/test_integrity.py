"""Regression cases for packaging, interrupted writes and invalid performance flags."""
from pathlib import Path
import sys, tempfile, unittest, zipfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'skills/mimiscore/scripts'))
from band import pipeline, bundle
from band.model import dump, read, validate
from band.fixtures import sample


original_step = pipeline.run_step


def stub_step(step, dest, out, doc, plan):
    """Use small placeholders only to exercise the export life cycle."""
    ids = [tr['id'] for tr in doc['tracks']]
    if step == '01_master':
        original_step(step, dest, out, doc, plan)
    elif step == '02_audio':
        for key in ['mix', *ids]:
            dump(out/'wav'/(key+'.wav'), {})
        dump(out/'render.json', {})
        dump(out/'band.mid', {})
    elif step == '03_gp':
        dump(out/'band.gp', {})
        dump(out/'report.json', {'ok': True})
    else:
        dump(out/'pages.json', {})
        dump(out/'01_总谱/full.pdf', {})
        for key in ids:
            dump(out/'02_分谱'/(key+'.pdf'), {})
        for key in ['full', *ids]:
            dump(out/'MusicXML'/(key+'.musicxml'), {})


class Integrity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.take = self.root/'export'
        self.doc = sample('A')
        self.enterContext(patch.object(pipeline, 'run_step', stub_step))

    def test_existing_master_and_seal_survive_a_tool_rename(self):
        self.assertEqual(self.doc['schema'], 'bt/1')
        self.assertEqual(self.doc['artist'], 'MimiScore')
        self.doc.update(artist='Example Quartet', transcriber='Score Editor')
        with patch.object(pipeline, 'fingerprint', return_value={'bt.ps1': '0'*64}):
            pipeline.export(self.doc, self.take, 'export')
        before = pipeline.inventory(self.take)
        self.assertTrue(pipeline.status(self.take, True)['complete'])
        self.assertEqual(read(self.take/'01_master/master.json'), self.doc)
        with self.assertRaisesRegex(ValueError, '代码已变'):
            pipeline.export(self.doc, self.take, 'export', resume=True)
        self.assertEqual(before, pipeline.inventory(self.take))

    def test_invalid_marks_on_unlisted_actions(self):
        for kind, flags in [('guitar', {'dead': 'false'}), ('guitar', {'palmMute': 1}),
                            ('guitar', {'dead': True, 'palmMute': True}),
                            ('voice', {'dead': True}), ('keys', {'palmMute': True}),
                            ('guitar', {'accent': 'false'})]:
            doc = sample('A')
            key = next(t['id'] for t in doc['tracks'] if t['kind'] == kind)
            e = next(e for e in doc['events'] if e['track'] == key)
            e.update(flags)
            with self.subTest(kind=kind, flags=flags), self.assertRaises(ValueError):
                validate(doc)

    def test_bundle_cannot_alter_its_input(self):
        pipeline.export(self.doc, self.take, 'export')
        before = pipeline.inventory(self.take)
        for target in ('inside.zip', 'new/sub.zip'):
            with self.assertRaises(ValueError):
                bundle.players(self.take, self.take/target)
            self.assertEqual(before, pipeline.inventory(self.take))
            self.assertFalse((self.take/'new').exists())
            self.assertTrue(pipeline.status(self.take, True)['complete'])
        archive = self.root/'valid.zip'
        bundle.players(self.take, archive)
        with zipfile.ZipFile(archive) as f:
            self.assertIsNone(f.testzip())
            self.assertIn('index.html', f.namelist())
        image = archive.read_bytes()
        with self.assertRaises((FileExistsError, ValueError)):
            bundle.players(self.take, archive)
        self.assertEqual(image, archive.read_bytes())

    def test_bundle_fails_without_publishing_partial_file(self):
        pipeline.export(self.doc, self.take, 'export')
        out = self.root/'partial.zip'
        with patch.object(zipfile.ZipFile, 'write', side_effect=OSError('write failed')):
            with self.assertRaises(OSError):
                bundle.players(self.take, out)
        self.assertFalse(out.exists())

    def test_failed_resume_keeps_edits_and_missing_output_unsealed(self):
        pipeline.export(self.doc, self.take, 'export', until='02_audio')
        stage = self.take/'02_audio'
        receipt = stage/'receipt.json'
        meta = read(receipt)
        (stage/'band.mid').unlink()
        del meta['files']['band.mid']
        receipt.unlink()
        dump(receipt, meta)
        before = pipeline.inventory(self.take)
        with self.assertRaises(ValueError):
            pipeline.export(self.doc, self.take, 'export', resume=True)
        self.assertEqual(before, pipeline.inventory(self.take))

    def test_no_resuming_past_an_unexpected_file(self):
        pipeline.export(self.doc, self.take, 'export', until='01_master')
        dump(self.take/'keep.json', {'manual': True})
        before = pipeline.inventory(self.take)
        with self.assertRaises(ValueError):
            pipeline.export(self.doc, self.take, 'export', resume=True)
        self.assertEqual(before, pipeline.inventory(self.take))

    def test_allow_normal_paused_and_sealed_run(self):
        pipeline.export(self.doc, self.take, 'export', until='02_audio')
        self.assertFalse(pipeline.status(self.take)['complete'])
        self.assertTrue(pipeline.export(self.doc, self.take, 'export', resume=True)['complete'])
        self.assertTrue(pipeline.status(self.take, True)['complete'])
