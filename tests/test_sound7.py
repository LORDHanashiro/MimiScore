"""Independent note-off, pitch wheel and on-disk PCM probes for articulations."""
import os
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import mido
import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'skills/mimiscore/scripts'))
from band import render
from band.model import release_tick
from band.playback_check import verify_midi


def score(kind='guitar', **fields):
    part = dict(id='a', name='A', kind=kind, program=27)
    note = dict(id='first', source='solo', track='a', t=0, n=69, d=960, v=96, gate=1)
    if kind in ('guitar','bass'):
        part['tuning'] = [40,45,50,55,59,64] if kind=='guitar' else [28,33,38,43]
        note.update(string=1, fret=5 if kind=='guitar' else 12, n=69 if kind=='guitar' else 55)
    note.update(fields)
    return dict(schema='bt/1', title='Pulse', artist='', edition='study', transcriber='',
                ppq=960, key=0, offset=0, tracks=[part], events=[note],
                bars=[dict(ticks=3840,num=4,den=4,bpm=x) for x in (60,120)])


def readback(path):
    tick = 0
    span = {}
    wheel = {}
    notes = []
    for msg in mido.MidiFile(path).tracks[1]:
        tick += msg.time
        if msg.type=='control_change' and msg.control==6:
            span[msg.channel] = msg.value
        elif msg.type=='pitchwheel':
            wheel[tick] = msg.pitch*span[msg.channel]/8192
        elif msg.type in ('note_on','note_off'):
            notes.append((tick,msg.note))
    return notes, wheel


def hz(wav, t):
    sample = wav[round(44100*(t-.04)):round(44100*(t+.04))]
    return int(np.argmax(abs(np.fft.rfft(sample*np.hanning(len(sample)),n=44100))))


class SoundSeven(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=os.getenv('BT_TEST_OUTPUT'))
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def take(self, doc, name):
        before = deepcopy(doc)
        out = self.root/name
        info = render.render(doc, out)
        report = render.midi(doc, out/'out.mid')
        self.assertEqual(doc, before)
        x, rate = sf.read(out/'a.wav')
        self.assertEqual(rate,44100)
        return x.mean(1), *readback(out/'out.mid'), info, report

    def test_legacy_multi_target_onset(self):
        old=score('voice',targets=[[0,69],[480,67]],bend=[[0,1],[.2,0],[.5,-2],[1,-2]])
        _,_,wheel,_,_=self.take(old,'targets')
        self.assertAlmostEqual(wheel.get(0,0),0,places=2)
        self.assertAlmostEqual(wheel[480],-2,places=2)
        old['events'][0]['curveIncludesTargets']=True
        _,_,wheel,_,_=self.take(old,'curve')
        self.assertAlmostEqual(wheel[0],1,places=2)

    def test_listening_limits(self):
        from band.playback_check import playback_warnings
        d=score(dead=True)
        d['tracks'][0]['pan']=-1
        self.assertEqual({v['code'] for v in playback_warnings(d,midi=True)},{'dead-pitched','pan-wav-only'})
        d=score(legatoToNext=True)
        for midi in [False,True]:
            self.assertIn('legato-not-rendered',{v['code'] for v in playback_warnings(d,midi=midi)})

    def test_chord_staccato_and_short_explicit_gate(self):
        for i,(mark,gate,end) in enumerate([(False,.9,864),(True,.9,480),(True,.25,240)]):
            doc = score(staccato=mark, gate=gate)
            e = doc['events'][0]
            doc['events'].append(dict(e,id='second',string=2,n=64))
            wav,notes,_,_,_ = self.take(doc,str(i))
            self.assertEqual(release_tick(e),end)
            self.assertEqual(notes,[(0,69),(0,64),(end,69),(end,64)])
            last = np.flatnonzero(abs(wav)>.001)[-1]/44100
            self.assertAlmostEqual(last,end/960+.034,delta=.01)

    def test_staccato_keeps_explicit_targets_and_sweep(self):
        for doc in [score('voice', targets=[[0,69],[720,71]]),
                    score(bend=[[0,0],[.75,2],[1,2]]),
                    score('keys',sweep=[[0,69,960,96]]),
                    score('drums',n=42)]:
            doc['events'][0]['staccato'] = True
            _,notes,_,info,_ = self.take(doc,doc['tracks'][0]['kind'])
            self.assertEqual(notes[-1][0],960)
            self.assertTrue(info['warnings'])

    def test_direction_alone_has_no_invented_target(self):
        doc = score('bass',slide='up')
        doc['events'].append(dict(doc['events'][0],t=960,id='next',n=62,fret=19))
        del doc['events'][1]['slide']
        wav,_,wheel,info,report = self.take(doc,'direction')
        self.assertEqual(wheel,{})
        self.assertAlmostEqual(hz(wav,.85),196,delta=2)
        for result in [info,report]:
            self.assertIn('first',str(result['warnings']))

    def test_slide_is_continuous_and_wide(self):
        for semis,mid,end in [(14,294,440),(-7,160,131)]:
            doc = score('bass',slide='up' if semis>0 else 'down',
                        bend=[[0,0],[.5,semis],[1,semis]])
            wav,notes,wheel,_,_ = self.take(doc,str(semis))
            self.assertEqual(notes,[(0,55),(960,55)])
            self.assertAlmostEqual(hz(wav,.25),mid,delta=3)
            self.assertAlmostEqual(hz(wav,.75),end,delta=2)
            for tick,val in [(240,semis/2),(480,semis),(960,0)]:
                self.assertAlmostEqual(wheel[tick],val,delta=.004)

    def test_bend_prebend_direct_and_release(self):
        for i,(curve,n,pitches) in enumerate([
                ([[0,0],[.25,2],[.75,2],[1,0]],69,[466,494,466]),
                ([[0,2],[.75,2],[1,0]],69,[494,494,466]),
                (None,71,[494,494,494])]):
            doc = score(n=n,fret=n-64)
            if curve:doc['events'][0]['bend'] = curve
            wav,notes,wheel,_,_ = self.take(doc,str(i))
            self.assertEqual(notes,[(0,n),(960,n)])
            self.assertEqual(bool(wheel),bool(curve))
            for t,p in zip([.125,.5,.875],pitches):
                self.assertAlmostEqual(hz(wav,t),p,delta=3)
            if curve:
                self.assertAlmostEqual(wheel[0],curve[0][1],delta=.003)
                self.assertAlmostEqual(wheel[840],1,delta=.003)
                self.assertEqual(wheel[960],0)

    def test_tempo_change_and_release_during_glide(self):
        doc = score(t=2880,d=1920,gate=.75,bend=[[0,0],[1,4]])
        wav,notes,wheel,_,report = self.take(doc,'tempo')
        self.assertEqual(notes,[(2880,69),(4320,69)])
        self.assertAlmostEqual(hz(wav,4.0),494,delta=3)
        self.assertAlmostEqual(wheel[3840],2,delta=.003)
        self.assertAlmostEqual(wheel[4319],3,delta=.005)
        self.assertIn('first',str(report['warnings']))

    def test_low_entry_and_actual_delayed_entry(self):
        doc = score('voice',bend=[[0,-2],[.25,0],[1,0]],attack=.2)
        wav,notes,wheel,info,report = self.take(doc,'approach')
        self.assertEqual(info['articulationChecks']['voiceAttack'],1)
        self.assertIn('wav-envelope',str(report['warnings']))
        self.assertEqual(notes,[(0,69),(960,69)])
        self.assertAlmostEqual(wheel[120],-1,delta=.003)
        self.assertAlmostEqual(hz(wav,.125),415,delta=3)
        self.assertAlmostEqual(hz(wav,.32),440,delta=3)
        self.assertLess(np.std(wav[:2205]),np.std(wav[8820:11025])*.22)
        late,notes,wheel,_,_ = self.take(score('voice',t=240),'late')
        self.assertEqual(notes[0],(240,69))
        self.assertEqual(wheel,{})
        self.assertEqual(abs(late[:11025]).max(),0)

    def test_damaged_wheel_and_waveform(self):
        doc = score(bend=[[0,0],[.5,2],[1,2]])
        path = self.root/'bend.mid'
        render.midi(doc,path)
        mf = mido.MidiFile(path)
        for m in mf.tracks[1]:
            if m.type=='pitchwheel':m.pitch = 0
        bad = self.root/'bad.mid'
        mf.save(bad)
        with self.assertRaisesRegex(ValueError,'first.*MIDI'):verify_midi(doc,bad)
        with patch.object(render,'arc',lambda e:[[0,0],[1,0]]), self.assertRaisesRegex(ValueError,'first.*WAV'):
            render.render(doc,self.root/'flat')
        original = render.sound
        for field,doc in [('attack',score('voice',attack=.25)),('staccato',score(staccato=True))]:
            def damaged(e,*args,**kwargs):
                altered = e.copy()
                del altered[field]
                return original(altered,*args,**kwargs)
            with patch.object(render,'sound',damaged), self.assertRaisesRegex(ValueError,'first.*WAV'):
                render.render(doc,self.root/field)

    def test_audible_attack_and_plain_staccato(self):
        doc = score('voice',attack=.25,staccato=True)
        render.render(doc,self.root/'plain',plain=True)
        x,_ = sf.read(self.root/'plain/a.wav')
        self.assertEqual(abs(x[26000:]).max(),0)
        original = render.sound
        def no_ramp(e,*args,**kwargs):
            y = original(e,*args,**kwargs)
            y[1:11025] *= 11025/np.arange(1,11025)
            return y
        with patch.object(render,'sound',no_ramp), self.assertRaisesRegex(ValueError,'慢起音'):
            render.render(doc,self.root/'ramp')

    def test_fast_slide_and_untouched_other_string(self):
        doc = score(d=120,bend=[[0,0],[.125,5],[1,5]],slide='up')
        doc['events'].append(dict(id='held',source='solo',track='a',t=0,n=64,d=240,
                                  v=96,gate=1,string=2,fret=5))
        path = self.root/'rapid.mid'
        render.midi(doc,path)
        notes,wheel = readback(path)
        self.assertAlmostEqual(wheel[6],2,delta=.003)
        self.assertEqual(notes,[(0,69),(0,64),(120,69),(240,64)])
        mf = mido.MidiFile(path)
        held = next(m.channel for m in mf.tracks[1] if m.type=='note_on' and m.note==64)
        self.assertFalse(any(m.type=='pitchwheel' and m.channel==held for m in mf.tracks[1]))
        next(m for m in mf.tracks[1] if m.type=='pitchwheel' and m.pitch).pitch = 0
        bad = self.root/'mid-curve.mid'
        mf.save(bad)
        with self.assertRaisesRegex(ValueError,'first.*MIDI'):verify_midi(doc,bad)

    def test_prebend_must_precede_the_pick(self):
        doc = score(bend=[[0,2],[.75,2],[1,0]])
        path = self.root/'pre.mid'
        render.midi(doc,path)
        mf = mido.MidiFile(path)
        tr = mf.tracks[1]
        index = next(i for i,m in enumerate(tr) if m.type=='note_on')
        self.assertEqual(tr[index-1].type,'pitchwheel')
        tr[index],tr[index-1] = tr[index-1],tr[index]
        bad = self.root/'after.mid'
        mf.save(bad)
        with self.assertRaisesRegex(ValueError,'first.*MIDI'):verify_midi(doc,bad)
        render.render(doc,self.root/'plain-bend',plain=True)
        x,_ = sf.read(self.root/'plain-bend/a.wav')
        self.assertGreater(np.std(x[43218:44100]),.08)
