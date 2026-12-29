"""Synthetic score mutations only. The WAV provides a clock and fingerprint."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/mimiscore/scripts'))
from band.fixtures import sample
from band.layers import inspect_layers
from band.model import hashobj, sha


class Layers(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ref = Path(temp.name) / 'clock.wav'
        with wave.open(str(self.ref), 'wb') as f:
            f.setparams((1, 2, 8000, 0, 'NONE', 'NONE'))
            f.writeframes(bytes(12 * 16000))
        self.d = sample('A')
        self.notes = {e['id']: e for e in self.d['events']}
        self.keys = dict(id='p1', owner='K', span=[4.3, 6.3], role='piano', route='written',
                         part='keys', ids=['A-055', 'A-056'], observation='和弦一击后渐弱', alternative='弦乐持续')
        self.pm = dict(id='pm1', owner='G', span=[8.3, 9.2], role='guitar', route='written',
                       part='bed', ids=['A-114', 'A-115', 'A-116'], technique='palmMute',
                       observation='低弦三次短促起音，音高可辨', alternative='只有手指收音')

    def check_rows(self, *rows, **fields):
        data = dict(recording=sha(self.ref), layers=list(rows))
        data.update(fields)
        old = copy.deepcopy((self.d, data))
        r = inspect_layers(self.ref, self.d, data)
        self.assertEqual(old, (self.d, data))
        self.assertEqual(r['master'], hashobj(self.d))
        self.assertEqual(r['recording'], sha(self.ref))
        self.assertEqual(r['ok'], not r['errors'])
        return r

    def test_example(self):
        r = self.check_rows(self.keys, self.pm)
        self.assertTrue(r['ok'])
        self.assertFalse(r['unresolved'])
        self.assertEqual(r['owners'], {'p1': 'K', 'pm1': 'G'})
        self.assertEqual(r['parts'], {'p1': 'keys', 'pm1': 'bed'})
        self.assertEqual({x['carrier'] for x in r['losses']}, {'MIDI', 'WAV'})
        self.assertEqual(set(r['carriers'].values()), {'untested'})
        self.assertEqual([e['position'] for e in r['layers'][1]['observed']], ['5+0', '5+480', '5+960'])

    def test_strings_label_is_not_a_second_sound(self):
        self.notes['A-055']['source'] = '弦乐缩编'
        keys = next(t for t in self.d['tracks'] if t['id'] == 'keys')
        keys.update(name='钢琴与弦乐', player='K')
        strings = dict(self.keys, role='strings', id='s1', ids=['A-055'])
        self.assertIn('program 0', str(self.check_rows(strings)['errors']))
        r = self.check_rows(self.keys, dict(strings, route='reduced', reason='仅留下同音'))
        self.assertTrue(r['ok'])
        self.assertEqual(r['unresolved'], ['s1'])
        self.assertIn('players', [x['carrier'] for x in r['losses']])
        self.d['tracks'].append(dict(keys, id='s', name='弦乐', program=48))
        self.d['events'].append(dict(self.notes['A-055'], id='x', track='s'))
        strings.update(part='s', ids=['x'])
        r = self.check_rows(self.keys, strings)
        self.assertTrue(r['ok'])
        self.assertEqual(r['layers'][1]['program'], 48)
        self.assertEqual(r['sharedKeys'], {'K': ['keys', 's']})
        self.assertFalse(self.check_rows(dict(strings, role='piano'))['ok'])
        self.assertFalse(self.check_rows(dict(strings, program=49))['ok'])
        self.assertFalse(self.check_rows(dict(strings, role='other'))['ok'])
        self.assertTrue(self.check_rows(dict(strings, role='other', program=48))['ok'])

    def test_muting_is_not_duration(self):
        e = self.notes['A-115']
        e.update(palmMute=False, gate=.1, d=120)
        row = dict(self.pm, ids=[e['id']])
        for mode in ('plain', 'staccato', 'dead', 'palmMute'):
            e.update(staccato=mode == 'staccato', dead=mode == 'dead', palmMute=mode == 'palmMute')
            for expected in ('plain', 'staccato', 'dead', 'palmMute'):
                r = self.check_rows(dict(row, technique=expected))
                self.assertEqual(r['ok'], expected == mode)
            if mode == 'dead':
                r = self.check_rows(dict(row, technique='dead'))
                self.assertIsNone(r['layers'][0]['observed'][0]['pitch'])
                self.assertIn('占位', str(r['losses']))
        e.update(dead=True)
        self.assertIn('冲突', str(self.check_rows(self.pm)['errors']))
        e.update(dead=False, palmMute='yes')
        self.assertFalse(self.check_rows(self.pm)['ok'])

    def test_holes_are_retained(self):
        missing = dict(id='s0', owner='K', role='strings', span=[0, 1], observation='另有持续音',
                       alternative='残响', route='missing', reason='删减前未核')
        opened = dict(missing, id='maybe', route='open', role='unknown')
        rejected = dict(missing, id='tail', route='rejected', reason='未听到独立起音，随钢琴一起衰减')
        self.notes['A-115']['status'] = 'candidate'
        r = self.check_rows(missing, opened, rejected, self.pm)
        self.assertTrue(r['ok'])
        self.assertEqual(r['unresolved'], ['maybe', 'pm1', 's0'])
        self.assertEqual(r['layers'][-1]['pending'], ['A-115'])
        self.assertFalse(self.check_rows(dict(missing, reason=''))['ok'])

    def test_bad_links(self):
        for patch in (dict(part='lead'), dict(part='bad'), dict(ids=['stale']), dict(ids=[]),
                      dict(ids=['A-114'] * 2), dict(span=[8.6, 9]), dict(span=[8, 13]), dict(span=[9, 8]),
                      dict(owner=' '), dict(observation=''), dict(alternative=''), dict(route='missing'),
                      dict(technique=None), dict(technique='short'), dict(role='bass')):
            with self.subTest(patch=patch):
                self.assertFalse(self.check_rows(dict(self.pm, **patch))['ok'])
        r = self.check_rows(self.pm, dict(self.pm, id='copy'))
        self.assertFalse(r['ok'])
        self.assertEqual(r['unresolved'], ['copy', 'pm1'])
        self.assertFalse(self.check_rows(self.pm, self.pm)['ok'])
        self.assertFalse(self.check_rows(self.pm, recording='old')['ok'])
        self.assertFalse(self.check_rows(self.pm, master='old')['ok'])
        self.assertFalse(self.check_rows()['ok'])
