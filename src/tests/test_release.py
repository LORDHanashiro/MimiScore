"""Fake credentials and paths are built at runtime; no real data is used."""
import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import release
class Packaging(unittest.TestCase):
    def test_source(self):
        files,common,info=release.load()
        self.assertTrue(set(common)<set(files))
        self.assertEqual(info['name'],'band-transcriber')
    def test_reference_workflow_is_portable(self):
        _,common,_=release.load()
        folder=release.PREFIX
        self.assertIn('references/research.md',common[folder+'SKILL.md'].decode())
        self.assertIn('上网检索',common['TRIAL.md'].decode())
        guide=common[folder+'references/research.md'].decode()
        for term in ('整份可用','局部可用','仅供线索','弃用','待核','原混','同源','references.tsv'):
            self.assertIn(term,guide)
        rows=common[folder+'references/references.tsv'].decode().splitlines()
        self.assertEqual(len(rows),1)
        self.assertTrue({'来源','独立审查证据','处理结论','使用条件'}<=set(rows[0].split('\t')))
    def test_privacy(self):
        for s in ['Z'+':\\'+'Users\\Example\\private','sk'+'-'+'x'*32,'password'+'=dummy-secret','05_'+'Work/example']:
            with self.subTest(probe=s[:2]), self.assertRaises(ValueError):
                release.scan('fixture.txt',s.encode())
        release.scan('fixture.txt',b'no credentials')
