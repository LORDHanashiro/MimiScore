"""Independent 960 PPQ fixtures. Expected seconds, channels and pitch are specified by hand."""
import sys,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import mido
import numpy as np
import soundfile as sf
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/band-transcription/scripts'))
from band.model import validate
from band.render import render,midi
from band.relisten import changes
from band.playback_check import verify_midi

def part(name,kind='voice',program=53,**opts):
    return dict(id=name,name=name,kind=kind,program=program,**opts)

def note(key,start,pitch,duration=960,**opts):
    return dict(id=key,track=key[0],source='test',t=start,n=pitch,d=duration,v=100,gate=1,**opts)

def music():
    return dict(schema='bt/1',ppq=960,key=0,offset=0,title='Scale',artist='',edition='test',transcriber='',
                bars=[dict(num=4,den=4,ticks=3840,bpm=b) for b in (60,120)],
                tracks=[part('v')],events=[note('v1',2880,60,1920,targets=[[0,60],[960,64]])])

def keyboard():
    return dict(music(),tracks=[part('p','keys',0)],events=[note('p1',0,60),note('p2',1920,69)])

def at(path,start,end):
    x,r=sf.read(path,start=round(start*44100),stop=round(end*44100))
    return x.mean(1)

def hz(x):
    return np.argmax(abs(np.fft.rfft(x*np.hanning(len(x)),n=44100)))

def messages(p):
    for tr in mido.MidiFile(p).tracks[1:]:
        t=0
        for m in tr:
            t+=m.time
            yield tr.name,t,m

class AudioContract(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=os.getenv('BT_TEST_OUTPUT'))
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def test_empty_and_expanded(self):
        d=keyboard();e=d['events'][1];e['sweep']=[]
        validate(d)
        render(d,self.root/'empty')
        self.assertAlmostEqual(hz(at(self.root/'empty/p.wav',2.05,2.28)),440,delta=2)
        path=self.root/'empty.mid';midi(d,path)
        self.assertEqual([m.note for _,_,m in messages(path) if m.type=='note_on'],[60,69])
        e['sweep']=[[0,69,480,90],[240,74,720,87]]
        validate(d)
        path=self.root/'chord.mid';midi(d,path)
        self.assertEqual([(t,m.note) for _,t,m in messages(path) if m.type=='note_on'],[(0,60),(1920,69),(2160,74)])
        for bad in ([[0,72,120,70]],[[0,69,970,70]],[[0,69,480,0]],[[1,69,24,60]],
                    [[0,69,420,50],[-1,65,100,60]],[[0,69,88,50],[120,128,120,60]],None,''):
            e['sweep']=bad
            with self.assertRaises(ValueError):validate(d)

    def test_variable_tempo(self):
        for b1,b2,before,after in [(60,120,3.78,4.1),(120,60,1.80,2.10),(60,60,3.7,4.2)]:
            d=music();d['bars'][0]['bpm']=b1;d['bars'][1]['bpm']=b2
            out=self.root/f'{b1}-{b2}';render(d,out)
            self.assertAlmostEqual(hz(at(out/'v.wav',before,before+.10)),262,delta=3)
            self.assertAlmostEqual(hz(at(out/'v.wav',after,after+.10)),330,delta=3)

    def test_gate_uses_score_ticks(self):
        d=music();d['events']=[note('v1',2880,60,1920)];d['events'][0]['gate']=.5
        render(d,self.root/'gate')
        self.assertGreater(abs(at(self.root/'gate/v.wav',3.9,3.99)).max(),.1)
        self.assertEqual(abs(at(self.root/'gate/v.wav',4.07,4.17)).max(),0)
        p=self.root/'gate.mid';midi(d,p)
        self.assertEqual([t for _,t,m in messages(p) if m.type=='note_off'],[3840])

    def test_wide_voice_targets(self):
        for step in (-14,-12,-11,11,12,14):
            d=music();d['events'][0]['targets'][1][1]=60+step
            p=self.root/(str(step)+'.mid');midi(d,p)
            span=None;point=None
            for _,t,m in messages(p):
                if m.type=='control_change' and m.control==6:span=m.value
                if t==3840 and m.type=='pitchwheel':point=m.pitch
            self.assertAlmostEqual(point*span/8192,step,delta=.004)

    def test_explicit_pan_is_absolute(self):
        g=part('a','guitar',27,tuning=[40,45,50,55,59,64],pan=-1)
        d=dict(music(),tracks=[g,dict(g,id='b')],events=[note(k,0,64,string=1,fret=0) for k in 'ab'])
        for i in range(2):
            d['tracks'].reverse();out=self.root/str(i);render(d,out)
            for name in 'ab':
                y,_=sf.read(out/(name+'.wav'))
                self.assertEqual(abs(y[:,1]).max(),0)
                self.assertGreater(abs(y[:,0]).max(),.1)
        self.assertEqual(changes(d,dict(d,tracks=d['tracks'][::-1]))['windows'],[])

    def test_port_wide_allocation(self):
        d=music();d['tracks'].append(part('w',program=54))
        d['events']=[note(k+'-held',0,55,1920) for k in 'vw']+[
            note(k+'-move',0,60,1920,targets=[[0,60],[960,v]]) for k,v in [('v',64),('w',58)]]
        p=self.root/'duo.mid';midi(d,p)
        addresses=[m.channel for _,t,m in messages(p) if m.type=='note_on']
        self.assertEqual(len(set(addresses)),4)
        d['tracks']=[part(k) for k in 'abcdefghijklmnop']
        d['events']=[note(k,0,60) for k in 'abcdefghijklmnop']
        with self.assertRaises(ValueError):midi(d,self.root/'exhaust.mid')

    def test_vocal_approach_is_not_an_extra_target(self):
        d=music()
        d['events']=[note('v1',0,68,480,targets=[[0,68]],bend=[[0,-1.8],[.5,0],[1,0]])]
        path=self.root/'approach.mid';midi(d,path)
        self.assertEqual([m.note for _,t,m in messages(path) if m.type=='note_on'],[68])
        self.assertEqual([m.pitch for _,t,m in messages(path) if m.type=='pitchwheel' and t==0],[-1229])

    def test_overlap_and_tied_unison(self):
        d=keyboard();d['events']=[note('p1',0,55),note('p2',480,55),note('p3',480,55)]
        p=self.root/'repeat.mid';midi(d,p)
        v=[m.channel for _,t,m in messages(p) if m.type=='note_on']
        self.assertEqual(len(v),3)
        self.assertNotIn(v[0],v[1:])

    def test_borrowed_channel_and_sung_unison(self):
        d=music()
        d['events']=[note('v'+str(i),0,60,480,targets=[[0,60],[240,n]]) for i,n in enumerate([64,58])]
        midi(d,self.root/'unison.mid')
        d['tracks'].append(part('w',program=54));d['events']=[]
        for i,k in enumerate('vwv'):
            d['events']+=[note(k+str(i),i*960,60,480),
                          note(k+str(i)+'b',i*960,61,480,targets=[[0,61],[240,64]])]
        path=self.root/'loan.mid';midi(d,path)
        file=mido.MidiFile(path);tr=file.tracks[1]
        j=max(i for i,m in enumerate(tr) if m.type=='program_change' and m.channel==2)
        tr[j+1].time+=tr[j].time
        del tr[j]
        bad=self.root/'loan-bad.mid';file.save(bad)
        with self.assertRaises(ValueError):verify_midi(d,bad)
        d=keyboard();path=self.root/'p.mid';midi(d,path)
        file=mido.MidiFile(path);tr=file.tracks[1]
        j=next(i for i,m in enumerate(tr) if m.type=='note_on')
        tr.insert(j,mido.Message('pitchwheel',pitch=4096))
        bad=self.root/'p-bad.mid';file.save(bad)
        with self.assertRaises(ValueError):verify_midi(d,bad)

    def test_control_and_channel_damage(self):
        write=mido.MidiFile.save
        for issue in ('channel','program','wheel','port','volume','track-identity','closure'):
            def bad(mf,p):
                tr=mf.tracks[1]
                if issue=='channel':next(m for m in tr if m.type=='note_off').channel=6
                if issue=='program':next(m for m in tr if m.type=='program_change').program=42
                if issue=='wheel':next(m for m in tr if m.type=='pitchwheel' and m.pitch).pitch=0
                if issue=='port':tr.insert(0,mido.MetaMessage('midi_port',port=2))
                if issue=='volume':tr.insert(0,mido.Message('control_change',control=7,value=0))
                if issue=='track-identity':tr.name='x'
                if issue=='closure':tr.insert(1,mido.Message('note_off',note=42,channel=1))
                write(mf,p)
            with self.subTest(issue=issue),patch.object(mido.MidiFile,'save',bad),self.assertRaises(ValueError):
                midi(music(),self.root/(issue+'.mid'))

    def test_stems_and_mix_damaged_together(self):
        write=sf.write
        for issue in ('swap','erased','lost-left'):
            d=keyboard();d['tracks'][0]['pan']=-.6
            def bad(p,y,*args,**kw):
                if kw.get('subtype')=='PCM_24':
                    y=y.copy()
                    if issue=='swap':y=y[:,::-1]
                    if issue=='erased':y[88200:]=0
                    if issue=='lost-left':y[:,0]=0
                return write(p,y,*args,**kw)
            with self.subTest(issue=issue),patch.object(sf,'write',bad),self.assertRaises(ValueError):
                render(d,self.root/issue)

    def test_invalid_identity_and_target(self):
        for k,v in [('gate',True),('n',True),('t',False),('targets',[[0,60],[960,64]]),('expression',[[0,1],[.5,128]])]:
            d=keyboard();d['events'][0][k]=v
            with self.assertRaises(ValueError):validate(d)
        d=music();d['events'][0]['gate']=.4
        with self.assertRaises(ValueError):validate(d)
        d=keyboard();d['tracks'][0]['pan']=float('nan')
        with self.assertRaises(ValueError):validate(d)
