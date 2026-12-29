"""Black-box controls for rehearsal timing, MIDI capacity, and pre-mix WAV faults."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mido
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'skills/mimiscore/scripts'))
from band import render, review


def score(bpm=(60, 120)):
    return dict(schema='bt/1', ppq=960, offset=.25, key=0, title='Clock', artist='',
                transcriber='', edition='test', tracks=[dict(id='a', name='A', kind='keys', program=0)],
                bars=[dict(num=4, den=4, bpm=b, ticks=3840) for b in bpm], events=[])


def event(name, t=0, n=60, d=960, track='a', gate=1, **opt):
    return dict(id=name, t=t, n=n, d=d, track=track, gate=gate, v=96, source='control', **opt)


class SoundSix(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=os.environ.get('BT_TEST_OUTPUT'))
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_rehearsal_gaps(self):
        for bpm, gap, required in [((60,120),.5,.6), ((120,60),1.,.9),
                                   ((60,120),.5,.5), ((120,60),1.,1.)]:
            for code in ['breath','switch']:
                with self.subTest(bpm=bpm, required=required, code=code):
                    doc = score(bpm)
                    doc['tracks'][0].update(kind='voice', program=53, player='one')
                    if code == 'switch':
                        doc['tracks'].append(dict(id='b', name='B', kind='keys', program=1,
                                                  player='one', switchSeconds=required))
                    doc['events'] = [event('first', 2880, d=1920, gate=.5, breathAfter=required),
                                     event('next', 4800, track='a' if code=='breath' else 'b')]
                    issues = [x for x in review.issues(doc) if x['code']==code]
                    self.assertEqual(len(issues), int(gap < required))
                    if issues:
                        self.assertAlmostEqual(issues[0]['available'], gap)

    def test_sweep_switch_tracks_latest_child_end(self):
        doc = score()
        doc['tracks'][0]['player'] = 'one'
        doc['tracks'].append(dict(id='b', name='B', kind='voice', program=53,
                                  player='one', switchSeconds=.6))
        doc['events'] = [event('s',2880,d=1920,gate=.1,sweep=[[0,60,960,90],[480,67,120,90]]),
                         event('next',4800,track='b')]
        issues = [x for x in review.issues(doc) if x['code']=='switch']
        self.assertEqual(len(issues), 1)
        self.assertAlmostEqual(issues[0]['available'], .5)
        doc['events'][0].update(gate=1,sweep=[[0,60,480,90]])
        self.assertFalse([x for x in review.issues(doc) if x['code']=='switch'])

    def test_shift_boundary(self):
        for bpm, ticks, expect in [((60,120),72,37.5), ((120,60),72,None),
                                   ((60,120),96,50.), ((60,120),97,None)]:
            doc = score(bpm)
            doc['tracks'][0].update(kind='guitar', program=26, tuning=[40,45,50,55,59,64])
            doc['events'] = [event('x',2880,n=64,d=1920,gate=1-ticks/1920,string=1,fret=0),
                             event('z',4800,n=70,string=1,fret=6)]
            self.assertEqual([x['gapMs'] for x in review.issues(doc) if x['code']=='shift'],
                             [] if expect is None else [expect])

    def test_busy_and_idle_midi_channels(self):
        doc = score()
        doc['events'] = [event('a1'), event('a2',d=1440)]
        for i in range(1,15):
            key = 'p'+str(i)
            doc['tracks'].append(dict(id=key, name=key, kind='keys', program=i))
            doc['events'].append(event(key,t=2400,n=54+i,track=key))
        file = self.root/'borrow.mid'
        render.midi(doc,file)
        mf = mido.MidiFile(file)
        program = {}
        seen = {}
        for msg in mido.merge_tracks(mf.tracks):
            if msg.type=='program_change':program[msg.channel] = msg.program
            if msg.type=='note_on' and msg.velocity:
                self.assertNotEqual(msg.channel,9)
                seen.setdefault(program[msg.channel], []).append(msg.channel)
        self.assertEqual(set(seen),set(range(15)))
        self.assertEqual(len(set(seen[0])),2)
        self.assertEqual(len({seen[i][0] for i in range(1,15)}),14)
        for ev in doc['events']:ev['t']=0
        with self.assertRaisesRegex(ValueError,'通道'):
            render.midi(doc,self.root/'over.mid')

    def test_many_tracks_few_simultaneous_notes(self):
        doc = score()
        doc['tracks'] = [dict(id='k'+str(i),name='K',kind='keys',program=i) for i in range(18)]
        doc['events'] = [event(tr['id'], t=i*240, track=tr['id'],d=120) for i,tr in enumerate(doc['tracks'])]
        stats = render.midi(doc,self.root/'short.mid')
        self.assertEqual(stats['attacks'],18)

    def test_missing_or_doubled_actions_before_mix(self):
        expand = render.playevents
        for name, second in [('chord',event('y',n=64)),('same',event('y')),
                             ('sweep',event('y',sweep=[[0,60,480,90],[120,64,480,80]]))]:
            doc = score()
            doc['events'] = [event('x'),second]
            for fault in ('lose','duplicate','silent'):
                def bad(e):
                    for idx,row in enumerate(expand(e)):
                        if e['id']=='y' and idx==int(name=='sweep'):
                            if fault=='lose':continue
                            if fault=='duplicate':yield row
                            if fault=='silent':row=dict(row,v=0)
                        yield row
                with self.subTest(name=name,fault=fault),patch.object(render,'playevents',bad):
                    with self.assertRaisesRegex(ValueError,'WAV'):
                        render.render(doc,self.root/(name+fault))

    def test_pitch_and_missing_wave_before_mix(self):
        snd = render.sound
        doc = score()
        doc['events'] = [event('x'),event('y',n=69)]
        for fault in ('argument','oscillator','mute'):
            def bad(e,*args,**kw):
                if e['id']!='y':return snd(e,*args,**kw)
                if fault=='argument':return snd(dict(e,n=e['n']+7),*args,**kw)
                wave = snd(e,*args,**kw)
                if fault=='mute':return np.zeros_like(wave)
                return np.sin(2*np.pi*659.25*np.arange(len(wave))/44100)
            with self.subTest(fault=fault),patch.object(render,'sound',bad):
                with self.assertRaisesRegex(ValueError,'y.*WAV'):
                    render.render(doc,self.root/fault)
        self.assertEqual(render.render(doc,self.root/'good')['dryPitchChecks'],2)

    def test_no_false_block_for_short_and_low_notes(self):
        doc = score((120,90))
        doc['events'] = [event('low',n=21),event('short',n=48,d=15),
                         event('top',n=107),event('quiet',n=60,d=120,attack=.6)]
        self.assertEqual(render.render(doc,self.root/'ok')['sourceChecks'],4)
