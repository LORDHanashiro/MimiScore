"""Regression checks for musical review. No ground truth inferred from a score."""
import sys, unittest, tempfile, copy, json, wave
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/mimiscore/scripts'))
from band.model import validate, hashobj, sha
from band.fixtures import sample
from band.actions import prompts, guitar_actions, rehearsal, followup

def get(d,k):
    return next(x for x in d['events'] if x['id']==k)

class Actions(unittest.TestCase):
    def test_antiphase_clips(self):
        import soundfile as sf, numpy as np
        from band.analysis import blind
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'a.wav';folder=Path(t)/'clips'
            x=np.sin(np.arange(16000)*.2)*.35
            sf.write(p,np.stack((x,-x),axis=1),16000)
            blind([p,p],folder,0,1,2)
            got,sr=sf.read(folder/'anonymous/Q-00.wav')
            self.assertEqual(got.shape,(16000,2))
            self.assertGreater(max(abs(got[:,0]-got[:,1])),.1)

    def test_pitch_conflict(self):
        d=sample('A');e=next(x for x in d['events'] if x['track']=='voice')
        e.update(targets=[[0,e['n']],[480,e['n']+7]],curveIncludesTargets=True,bend=[[0,0],[1,0]])
        with self.assertRaisesRegex(ValueError,'字内目标'):validate(d)
        e['bend']=[[0,0],[.5,7],[1,7]]
        validate(d)

    def test_interior_clock_and_deletion(self):
        from band.relisten import changes
        a=sample('A');a['bars'][0]['bpm']=60
        v=next(e for e in a['events'] if e['track']=='voice')
        v.update(t=0,d=7680,targets=[[0,v['n']],[3840,v['n']+4]])
        b=copy.deepcopy(a)
        b['bars'][0]['bpm']=120;b['bars'][1]['bpm']=60
        r=changes(a,b,action=v['id'])
        self.assertEqual(r['changes'][0]['fields'],['clock'])
        self.assertTrue(r['windows'])
        b['events'].remove(get(b,v['id']))
        self.assertEqual(changes(a,b,action=v['id'])['changes'][0]['fields'],['removed'])
        self.assertEqual(changes(b,a,action=v['id'])['changes'][0]['fields'],['added'])

    def test_one_hand(self):
        from band.review import issues
        d=sample('A')
        for e in d['events']:
            if e['track']=='keys':e['hand']='R'
        self.assertIn('keyboard-reach',{r['code'] for r in issues(d)})

    def test_cymbals(self):
        d=sample('A')
        for e,n in zip(d['events'],[49,55,52,57]):e['n']=n
        self.assertEqual([p['gm'] for p in prompts(d) if p['code']=='drum-symbol'],[[49,55],[52,57]])
        for e,n in zip(d['events'],[39,45,42,46]):e['n']=n
        self.assertEqual([p['gm'] for p in prompts(d) if p['code']=='drum-symbol'],[[39,45]])
        self.assertIn('GM 39',rehearsal(d))

    def test_anonymous_files_are_bound(self):
        from band.analysis import blind,check_packet
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'a.wav';folder=Path(t)/'clips'
            with wave.open(str(p),'wb') as out:
                out.setparams((1,2,8000,0,'NONE','NONE'));out.writeframes(bytes(16000))
            blind([p,p],folder,0,1,2)
            self.assertEqual(len(check_packet(folder)),2)
            (folder/'anonymous/R1-00.wav').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'切片'):check_packet(folder)

    def test_attack_and_direct_control(self):
        d=sample('A')
        q=guitar_actions(d)['positions']
        self.assertEqual([(v['base'],v['fret'],v['curve'][1]) for v in q],[(69,5,[.125,2]),(69,5,[.75,2])])
        for k in ('A-028','A-077'):
            e=get(d,k); del e['bend']; e.update(n=71,fret=7)
        self.assertFalse(guitar_actions(d)['positions'])
        codes={p['code'] for p in prompts(d)}
        self.assertIn('guitar-entry',codes)
        self.assertIn('inner-strings',codes)
        self.assertEqual(get(d,'A-028')['n'],71)
        self.assertFalse(validate(d)['pending'])

    def test_bad_technique(self):
        for patch in [dict(bend=[[0,True],[1,2]]), dict(bend=[[0,0],[0,1]]),
                      dict(bend=[],bendTarget=2),dict(slide='left'),dict(bendTarget=9),
                      dict(bendTiming='later'),dict(bendTiming=[1,1]),dict(bendTiming=[2,62])]:
            d=sample('A');get(d,'A-028').update(patch)
            with self.subTest(patch=patch),self.assertRaisesRegex(ValueError,'A-028'):validate(d)

    def test_no_leak(self):
        d=sample('A');e=get(d,'A-028')
        e.update(status='candidate',comment='private note',id='private id',evidence='private data')
        out=rehearsal(d)
        self.assertNotIn('private',out)
        self.assertIn('2+0',out)
        self.assertIn('待核',out)
        d=sample('B');get(d,'B-002').update(status='candidate')
        self.assertIn('谱1（2+0）',rehearsal(d))

    def test_legacy_projections(self):
        d=sample('A')
        get(d,'A-028').update(bendTarget=0)
        v=next(e for e in d['events'] if e['track']=='voice')
        v.update(targets=[[0,v['n']],[480,v['n']+2]],bend=[[0,0],[.5,2],[1,2]])
        validate(d)
        self.assertIn('voice-curve',{p['code'] for p in prompts(d)})
        v['curveIncludesTargets']=True
        validate(d)
        self.assertNotIn('voice-curve',{p['code'] for p in prompts(d)})

    def test_voice_pairs_and_notes(self):
        d=sample('B')
        lead=[e for e in d['events'] if e['track']=='voice']
        d['events']=[e for e in d['events'] if e['track']!='back']
        d['events'] += [dict(e,id='x'+e['id'],track='back') for e in lead]
        lead[0].update(comment='八度待核')
        codes={p['code'] for p in prompts(d)}
        self.assertTrue({'voice-doubling','question-in-text'}<=codes)
        self.assertIn(lead[0]['id'],validate(d)['pending'])
        self.assertNotIn(lead[1]['id'],validate(d)['pending'])

    def test_omission_and_answer(self):
        d=sample('A');before=copy.deepcopy(d)
        before['events'].remove(get(before,'A-028'))
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'a.wav'
            with wave.open(str(p),'wb') as out:
                out.setparams((1,2,8000,0,'NONE','NONE'));out.writeframes(bytes(160000))
            item=dict(key='q1',span=[2,3],question='Is there a pickup?',observation='Audible transition',
                      alternative='Direct attack',decision='open',action='replay with bass muted')
            log=dict(recording=sha(p),master=hashobj(d),items=[item])
            r=followup(p,d,log)
            self.assertEqual(r['unresolved'],['q1'])
            item.update(decision='changed',ids=['A-028'],check='start revised')
            log.update(before=hashobj(before))
            self.assertEqual(followup(p,d,log,before)['items'][0]['changed'],['A-028'])
            for patch in (dict(ids=['A-077']),dict(span=[0,1]),dict(span=[0,11]),dict(span=[0]),dict(check='')):
                with self.assertRaises(ValueError):followup(p,d,dict(log,items=[dict(item,**patch)]),before)
            # Comments alone are not musical changes.
            fake=copy.deepcopy(d);get(fake,'A-028')['comment']='done'
            with self.assertRaises(ValueError):followup(p,d,dict(log,before=hashobj(fake)),fake)
            with self.assertRaises(ValueError):followup(p,d,dict(log,master='old'),before)
            with self.assertRaises(ValueError):followup(p,d,dict(log,recording='old'),before)
            with self.assertRaises(ValueError):followup(p,d,dict(log,items=[item,item]),before)
