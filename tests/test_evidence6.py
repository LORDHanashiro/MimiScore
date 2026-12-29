"""Independent onset counts, same-tick multiplicity, identity and onset boundaries."""
import sys,unittest,tempfile,wave,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/mimiscore/scripts'))
from band.observer import observe,timeline,note
from band.disputes import compare_notes,from_master
from band.listen_queue import make_queue,shortlist
from band.model import dump,sha,read
from band.fixtures import sample

class Evidence(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.p=Path(d.name)
        self.wav=self.p/'reference.wav'
        with wave.open(str(self.wav),'wb') as w:
            w.setparams((1,2,16000,0,'NONE','NONE')); w.writeframes(bytes(64000))
        self.h=sha(self.wav)
        self.counter=0
    def fixture(self,a,b,**extra):
        self.counter+=1
        src=self.p/f'evidence{self.counter}.json'
        out=self.p/f'report{self.counter}.json'
        doc=dict(schema='bt-evidence/1',audio=self.h,duration=2,layers={'raw':a,'written':b})
        dump(src,doc|extra)
        self.report=out
        self.src=src
        return compare_notes(self.wav,src,out,layer='raw',ms=20)
    def test_repeat_versus_sustain(self):
        a=[note('a','bass',50,.1,.7),note('b','bass',50,.145,.8)]
        r=self.fixture(a,a[:1])
        self.assertEqual(r['paired'],1)
        self.assertEqual(r['byReason'],{'observation-only:retrigger-or-sustain':1})
        self.assertEqual(self.fixture(a,a)['questions'],0)
    def test_time_assignment(self):
        # Greedily taking the nearest to 0.020 loses the 0.035 pairing.
        mk=lambda ts:[note(str(i),'drums',38,t,t+.03) for i,t in enumerate(ts)]
        self.assertEqual(self.fixture(mk([.02,.035]),mk([0,.021]))['paired'],2)
        self.assertEqual(self.fixture(mk([.0201]),mk([0]))['paired'],0)
        self.assertEqual(self.fixture(mk([.01,.03,.08]),mk([.03]))['paired'],1)
    def test_drum_count_and_identity(self):
        a=[note('1','drums',42,.2,.4),note('2','drums',38,.2,.4)]
        self.assertEqual(self.fixture(a,a[:1])['byReason'],{'observation-only':1})
        self.assertEqual(self.fixture(a,[dict(a[0],pitch=46),a[1]])['byReason'],{'drum-identity':1})
        self.assertEqual(self.fixture(a,a+[dict(a[0],id='x')])['byReason'],{'target-only':1})
    def test_unison_order_release_and_octaves(self):
        a=[note('1','keys',48,.2,.6),note('2','keys',48,.2,1.2)]
        self.assertEqual(self.fixture(a,[dict(a[1],id='1'),dict(a[0],id='2')])['questions'],0)
        self.assertEqual(self.fixture(a,[dict(a[0],end=.95),a[1]])['byReason'],{'release':1})
        self.assertEqual(self.fixture([a[0],dict(a[1],pitch=64)],
            [dict(a[1],pitch=60),dict(a[0],pitch=52)])['byReason'],{'octave':2})
    def test_coverage(self):
        a=[note('x','drums',38,.4,.5)]
        r=self.fixture(a,a+[note('y','voice',72,.3,.7)])
        self.assertEqual(r['questions'],0); self.assertIn('voice',r['uncovered'])
        self.assertEqual(self.fixture(a+[note('pre','drums',36,-.1,.1)],a)['status'],'needs-review')
        with self.assertRaises(ValueError):self.fixture(a,a,duration=1.1)
        with self.assertRaises(ValueError):self.fixture(a,a,audio='0'*64)
        with self.assertRaises(ValueError):self.fixture(a+a,a)
    def test_uncovered_and_scope(self):
        a=[note('x','drums',38,.4,.5)]
        self.fixture(a,a,requested=['drums'])
        master=self.p/'m.json';dump(master,sample('B'))
        r=compare_notes(self.wav,self.src,self.p/'mout.json',master)
        self.assertIn('voice',r['uncovered']);self.assertEqual(list(r['roles']),['drums'])
        r=compare_notes(self.wav,self.src,self.p/'gap.json',master,role='voice')
        self.assertEqual(r['status'],'uncovered')
        with self.assertRaises(FileExistsError):compare_notes(self.wav,self.src,self.report,master)
    def test_sung_targets_are_not_attacks(self):
        m=sample('B')
        rows=from_master(m)
        self.assertEqual(len(rows),len(m['events']))
        self.assertTrue(any(n['targets']>1 for n in rows))
        self.assertAlmostEqual(min(e['on'] for e in rows),.35)
    def test_equal_length_different_meter(self):
        from band.disputes import meter_review
        doc=sample('B')
        ev={'clock':[dict(numerator=3,denominator=4,start_time=1,end_time=2)]}
        self.assertEqual(meter_review(ev,doc,0,3)['conflicts'][0]['meters'],('3/4','6/8'))
        self.assertFalse(meter_review(ev,doc,2,3)['conflicts'])
        ev['clock'][0].update(numerator=6,denominator=8)
        self.assertFalse(meter_review(ev,doc,0,3)['conflicts'])
    def test_nonuniform_and_negative(self):
        bars=[dict(index=0,numerator=1,denominator=8,start_q='0/1',start_time=-.1,end_time=.15,beat_times=[-.1,.15]),
              dict(index=1,numerator=2,denominator=4,start_q='1/2',start_time=.15,end_time=1.65,beat_times=[.15,1.15,1.65])]
        sec=timeline(bars)[2]
        self.assertAlmostEqual(sec(1),.65)
        self.assertAlmostEqual(sec(2),1.4)
        bars[1]['start_q']='2/1'
        with self.assertRaises(ValueError):timeline(bars)
    def test_import_and_shortlist(self):
        bar=dict(index=0,numerator=4,denominator=4,start_q='0/1',start_time=0,end_time=2,beat_times=[0,.5,1,1.5,2])
        audio=dict(duration=2,sha256=self.h)
        dump(self.p/'manifest.json',dict(status='done',bandscribe_version='0.6.0',audio=audio,
            config=dict(instruments=['bass']),warnings=['secret-track-location'],summary=dict(tracks=dict(bass=2))))
        dump(self.p/'analysis.json',dict(bars=[bar],global_bpm=120))
        nn=[dict(pitch=49,bar=0,pos_q=str(v)+'/1',dur_q='1/2') for v in (1,2)]
        dump(self.p/'score.json',dict(schema_version=1,bars=[bar],tracks=[dict(id='secret-track-location',family='bass',notes=nn)]))
        dump(self.p/'notes/final_bass.json',[dict(instrument='bass',pitch=37,onset=t,offset=t+.2) for t in (.5,1)])
        src=self.p/'o.json'; dst=self.p/'diff.json'
        observe(self.wav,self.p,src)
        self.assertNotIn('secret-track-location',src.read_text(encoding='utf8'))
        r=compare_notes(self.wav,src,dst,layer='final_bass')
        self.assertEqual(r['byReason'],{'octave':2})
        before=sha(dst)
        q=make_queue(self.wav,dst,self.p/'clips')
        self.assertEqual(q['windows'],1);self.assertFalse(q['verifiedByEar'])
        self.assertEqual(before,sha(dst))
        with self.assertRaises(ValueError):make_queue(self.wav,dst,self.p/'clips')
        self.wav.write_bytes(b'changed')
        with self.assertRaises(ValueError):observe(self.wav,self.p,self.p/'newobs.json')
    def test_reject_other_rhythm_code(self):
        a=[note('d','drums',38,.1,.2)]
        self.fixture(a,a)
        other=self.p/'wrong.py'
        other.write_text("raise AssertionError('never run')",encoding='utf8')
        with self.assertRaisesRegex(ValueError,'版本'):
            compare_notes(self.wav,self.src,self.p/'q.json',layer='raw',rhythm=other)

if __name__=='__main__':unittest.main()
