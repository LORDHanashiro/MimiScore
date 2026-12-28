"""Check audible frequencies in saved PCM, not just non-zero peaks."""
from copy import deepcopy
import os,sys,unittest,tempfile
from pathlib import Path
import numpy as np
import soundfile as sf
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/band-transcription/scripts'))
from band.model import validate,Clock,read
from band.render import SR,render,check_wave,sound,midi
from band.relisten import changes

def tune():
    return dict(schema='bt/1',ppq=960,key=0,offset=0,title='Test',artist='',transcriber='',edition='test',
        bars=[dict(ticks=3840,num=4,den=4,bpm=120),dict(ticks=1920,num=2,den=4,bpm=90)],
        tracks=[dict(id='v',kind='voice',program=53,name='Voice')],
        events=[dict(id=str(i),track='v',source='one',t=i*960,d=960,v=90,gate=.84,n=69,lyric=word,targets=targets)
                for i,(word,targets) in enumerate([('do',[[0,69]]),('re',[[0,69]]),('mi',[[0,69],[480,72]])])])

class Sound(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(dir=os.getenv('BT_TEST_OUTPUT'))
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name)
    def test_two_syllables_and_one_melisma(self):
        d=tune();validate(d)
        for plain in (True,False):
            out=self.home/str(plain)
            info=render(d,out,plain)
            self.assertEqual(info['voicesChecked'],3)
            x,rate=sf.read(out/'v.wav')
            self.assertEqual(rate,SR)
            np.testing.assert_array_equal(x[:,0],x[:,1])
            x=x[:,0]
            for start,end,f in ((.06,.38,440),(.56,.88,440),(1.05,1.18,440),(1.28,1.405,523.25)):
                y=x[round(SR*start):round(SR*end)]
                self.assertLess(abs(y.mean()),.02)
                self.assertGreater(np.sum(np.diff(y>0)),(end-start)*f*1.8)
                peak=np.argmax(abs(np.fft.rfft(y*np.hanning(len(y)),n=SR)))
                self.assertAlmostEqual(peak,f,delta=3)
            for i in (0,1):
                seg=x[i*SR//2:(i+1)*SR//2]
                first,last=np.flatnonzero(abs(seg)>.001)[[0,-1]]/SR
                self.assertLess(first,.003)
                self.assertAlmostEqual(last,.47 if plain else .42,delta=.05)
                self.assertGreater(np.max(abs(seg[:round(.04*SR)])),.2)
        m=midi(d,self.home/'v.mid')
        self.assertEqual((m['attacks'],m['releases'],m['clockBars']),(3,3,2))
    def test_reject_dc_even_when_loud(self):
        for x in [np.ones(1000)*.64,np.zeros(1000),np.full(1000,np.nan)]:
            with self.assertRaises(ValueError):check_wave(x,'x',440)
    def test_monitors_and_no_truncation(self):
        d=tune();d['tracks'].append(dict(d['tracks'][0],id='v2',monitor=.25))
        d['events'].append(dict(d['events'][0],track='v2',id='second'))
        for length in (1,6):
            d['referenceSeconds']=length
            validate(d)
            r=render(d,self.home/str(length),True)
            self.assertEqual(r['frames'],max(round((Clock(d).s[-1]+1.25)*SR),length*SR))
            self.assertAlmostEqual(r['peakByPart']['v2']/r['peakByPart']['v'],.25,delta=.001)
        for key,value in [('monitor',0),('monitor',float('nan'))]:
            d['tracks'][1][key]=value
            with self.assertRaises(ValueError):validate(d)
    def test_pedal_crash_and_floor_tom(self):
        d=tune()
        for n,low in [(41,True),(44,False),(57,False)]:
            y=sound(dict(d['events'][0],n=n),'drums',Clock(d))
            peak=np.argmax(abs(np.fft.rfft(y,n=SR)))
            if low:self.assertTrue(76<peak<100)
            else:self.assertGreater(peak,3000)
    def test_other_tonal_parts(self):
        d=tune()
        for kind,n in (('guitar',64),('bass',40),('keys',65)):
            for plain in (False,True):
                y=sound(dict(d['events'][0],n=n),'%s'%kind,Clock(d),plain)
                self.assertAlmostEqual(np.argmax(abs(np.fft.rfft(y,n=SR))),440*2**((n-69)/12),delta=2)
    def test_both_clocks_and_filters(self):
        a=tune();b=deepcopy(a);b['events'][0]['t']=3840
        r=changes(a,b,'v',[2,2],'0')
        self.assertEqual(r['changes'][0]['before']['start'],0)
        self.assertEqual(r['changes'][0]['after']['start'],2)
        self.assertEqual(r['windows'][0]['start'],0)
        self.assertEqual(len(changes(a,b,action='1')['changes']),0)
        b=tune();b['bars'][0]['bpm']=90
        self.assertEqual(len(changes(a,b)['changes']),3)
        b=tune();b['layout']={'v':{'staffMm':6}}
        self.assertFalse(changes(a,b)['windows'])
        b['layout']['v']['staffMm']=0
        with self.assertRaises(ValueError):validate(b)
        with self.assertRaises(ValueError):changes(a,a,part='missing')
    def test_track_list_only_invalidates_affected_parts(self):
        a=tune();b=deepcopy(a)
        g=dict(id='s1',kind='guitar',program=27,name='One',tuning=[40,45,50,55,59,64])
        b['tracks'].append(g)
        self.assertTrue(changes(a,b)['trackOrderChanged'])
        self.assertFalse(changes(a,b)['windows'])
        b['events'].append(dict(id='q',source='g',track='s1',string=1,fret=0,n=64,t=0,d=960,v=85,gate=.95))
        c=deepcopy(b);c['tracks'].insert(0,dict(g,id='s2'))
        self.assertFalse(changes(b,c,'v')['windows'])
        self.assertEqual(changes(b,c)['changes'][0]['fields'],['stereoSide'])
