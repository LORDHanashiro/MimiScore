"""Simulated performers and listeners, never a musical acceptance certificate."""
from copy import deepcopy
from pathlib import Path
import sys, unittest, tempfile
import soundfile as sf
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/mimiscore/scripts'))
from band import crew, exchange, panel
from band.fixtures import sample
from band.analysis import blind
from band.model import dump,read,sha,hashobj
from band.pipeline import export


class Crew(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p=p=Path(tmp.name).resolve()
        self.ref=p/'sound.wav'
        sf.write(self.ref,np.sin(np.arange(44100*11)/80)*.1,44100)
        self.score=sample('A')
        self.plan=crew.draft(self.ref,'Round1',['voice=voice','lead=lead','bed=rhythm','bass=bass','kit=drums','keys=keys'])
        self.members={m['id']:m for m in self.plan['members']}
        for who,m in self.members.items():
            m['session']='thread-'+who
            if 'first' in m:m['first']='FIXTURE independent note '+who
        self.lock=crew.freeze(self.ref,self.plan)
        self.v=p/'take'
        crew.parts(self.score,self.plan,self.v,root=p)
        self.manifest=read(self.v/'manifest.json')
        self.ledger=dict(recording=sha(self.ref),layers=[])
        for name,owner in self.lock['owners'].items():
            spec=read(self.v/'spec'/(name+'.json'))
            folder=self.v/'parts'/name
            exchange.submit(p,spec|dict(next='inspect'),folder/'data/v1.json',folder/'v1.json')
            tr=next(t for t in self.score['tracks'] if t['id']==name)
            e=next(e for e in self.score['events'] if e['track']==name)
            item=dict(id='layer-'+name,owner=owner,role=tr['kind'],part=name,route='written',
                      ids=[e['id']],span=[0,10.5],observation='fixture note',alternative='overtone')
            if tr['kind'] in ('guitar','bass'):item['technique']='plain'
            self.ledger['layers'].append(item)
        self.folder=p/'reviews'
        self.args=p,self.ref,self.score,self.plan,self.lock,self.manifest,self.ledger
        self.forms=p/'forms'
        crew.stage(*self.args,self.forms)
        for f in self.forms.glob('*.json'):
            r=read(f)
            for row in r['rows']:
                row.update(span=[0,8],observation=f.stem+' '+row['part'],counter='fixture alternative')
                if 'upper' in row:row['upcheck']='fixture against '+row['upper']['by']
            dump(self.folder/f.name,r)

    def check(self,**kw):
        return crew.audit(*self.args,self.folder,**kw)

    def test_legacy_no_blind_claim(self):
        r=self.check()
        self.assertFalse(r['ok'])
        self.assertIsNone(r['panel'])
        self.assertEqual(len(r['blockers']),1)
        self.assertEqual(self.check(previous=r)['pins'],r['pins'])

    def test_minimal_cards(self):
        crew.brief(self.ref,self.plan,self.p/'cards')
        p=self.p/'cards/p3.txt'
        self.assertIn('闷',p.read_text(encoding='utf8'))
        self.assertNotIn('FIXTURE',p.read_text(encoding='utf8'))
        self.assertNotIn('thread-',p.read_text(encoding='utf8'))
        with self.assertRaises(FileExistsError):crew.brief(self.ref,self.plan,self.p/'cards')

    def test_overload_and_alias(self):
        for name,change in [('director',{'owns':['lead']}),('p1',{'owns':['voice','lead']}),
                            ('p1',{'session':'Thread-p2'}),('p1',{'first':self.members['p2']['first']}),
                            ('guitars',{'parent':'guitars'}),('technical',{'checks':['bed']})]:
            with self.subTest(name=name,change=change),self.assertRaises(ValueError):
                doc=deepcopy(self.plan)
                next(m for m in doc['members'] if m['id']==name).update(change)
                crew.freeze(self.ref,doc)

    def test_no_adjacent(self):
        for m in self.plan['members']:m['checks']=[]
        self.members['director']['checks']=['voice']
        with self.assertRaises(ValueError):crew.layout(self.plan)

    def test_two_steps_and_specific_target(self):
        cue=(self.forms/'cues/p3.txt').read_text(encoding='utf8')
        self.assertIn(sha(self.ref),cue)
        self.assertIn('1, 2. 0.000 – 10.500',cue)
        self.assertEqual(cue.count('10.500'),1)
        for text in ('guitars','FIXTURE','bed','thread-'):self.assertNotIn(text,cue.split('录音 ')[0]+cue.split('单位')[1])
        form=read(self.forms/'p3.json')
        self.assertEqual(form['submit'],'reviews/p3.json')
        self.assertEqual(form['dissentTo'],'director')
        up=next(x for x in form['rows'] if x['part']=='bed')
        self.assertEqual(up['test'],dict(by='guitars',statement=self.members['guitars']['first']))
        self.assertEqual(up['event'],self.ledger['layers'][2]['ids'][0])
        row=next(x for x in read(self.forms/'guitars.json')['rows'] if x['part']=='bed')
        self.assertEqual(row['upper']['by'],'director')
        self.assertEqual(row['test']['by'],'p3')
        self.assertEqual(row['anchor'],up['anchor'])

    def test_missing_return_label(self):
        (self.folder/'p3.json').rename(self.folder/'wrong.json')
        with self.assertRaisesRegex(ValueError,'missing=.*p3.json.*extra=.*wrong.json'):self.check()

    def test_supervisor_must_review_both_ways(self):
        f=self.folder/'guitars.json'
        saved=f.read_bytes()
        for edit in ({'upcheck':''},{'upcheck':'fixture alternative'},{'test':{}},{'anchor':-1}):
            r=read(f);r['rows'][0].update(edit)
            f.unlink();dump(f,r)
            with self.subTest(edit=edit),self.assertRaises(ValueError):self.check()
            f.write_bytes(saved)

    def test_technical_staff_cannot_take_player_tasks(self):
        staff=dict(id='support1',role='support',parent='technical',ticket='Check input clock.',session='work17')
        self.plan['members'].append(staff)
        crew.brief(self.ref,self.plan,self.p/'tech')
        self.assertIn(staff['ticket'],(self.p/'tech/support1.txt').read_text(encoding='utf8'))
        crew.freeze(self.ref,self.plan)
        for field,value in [('parent','guitars'),('checks',['bed']),('owns',['bed']),('ticket','')]:
            with self.subTest(field=field),self.assertRaises(ValueError):
                plan=deepcopy(self.plan);plan['members'][-1][field]=value;crew.freeze(self.ref,plan)

    def test_locked_first_and_stale_clock(self):
        self.members['analysis']['first']='revision'
        with self.assertRaisesRegex(ValueError,'首听'):self.check()
        self.members['analysis']['first']='FIXTURE independent note analysis'
        self.score['offset']+=.02
        with self.assertRaisesRegex(ValueError,'合稿'):self.check()

    def test_review_proof(self):
        for name in ('director','guitars','p3'):
            p=self.folder/(name+'.json')
            saved=p.read_bytes()
            for edit in ({'counter':''},{'span':[9,10]},{'span':[0,.1]},{'kind':'invalid'}):
                with self.subTest(reviewer=name,edit=edit),self.assertRaises(ValueError):
                    obj=read(p);obj['rows'][0].update(edit);p.unlink();dump(p,obj)
                    self.check()
                p.write_bytes(saved)

    def test_direct_dissent_survives(self):
        p=self.folder/'p3.json'
        saved=p.read_bytes()
        obj=read(p);obj['rows'][0]['dissent']=['Q42'];p.unlink();dump(p,obj)
        old=self.check()
        self.assertEqual(old['issues'],['Q42'])
        p.write_bytes(saved)
        self.assertEqual(self.check(previous=old)['issues'],['Q42'])
        old['team']['unmapped']=[]
        with self.assertRaisesRegex(ValueError,'上一份'):self.check(previous=old)

    def test_first_objection_cannot_be_erased(self):
        self.members['p1']['dissent']=['early']
        self.lock.update(crew.freeze(self.ref,self.plan))
        self.members['p1']['dissent']=[]
        with self.assertRaisesRegex(ValueError,'异议不得删除'):self.check()
        self.members['p1']['dissent']='early'
        with self.assertRaisesRegex(ValueError,'编号数组'):self.check()

    def test_wrong_part_for_player(self):
        self.members['p1']['role']='drums'
        with self.assertRaisesRegex(ValueError,'职责与声部'):
            crew.parts(self.score,self.plan,self.p/'swapped',root=self.p)
        self.lock.update(crew.freeze(self.ref,self.plan))
        with self.assertRaisesRegex(ValueError,'职责与声部'):self.check()

    def test_cannot_reuse_original_id(self):
        prior=self.check()
        self.ledger['layers'][0]['observation']='someone else'
        # Regenerate a complete batch of reviews for the changed ledger.
        out=self.p/'new'
        newforms=self.p/'newforms'
        crew.stage(*self.args,newforms)
        for f in self.folder.iterdir():
            dst=newforms/f.name
            obj=read(f);obj['stamp']=read(dst)['stamp']
            dump(out/f.name,obj)
        self.folder=out
        with self.assertRaisesRegex(ValueError,'原始层消失'):self.check(previous=prior)

    def test_stale_submission_even_if_identical_music(self):
        p=self.v/'parts/bed'
        spec=read(self.v/'spec/bed.json')|dict(rev=2,previous=read(p/'v1.json')['recordHash'],next='review again')
        exchange.submit(self.p,spec,p/'data/v1.json',p/'v2.json')
        with self.assertRaisesRegex(ValueError,'复核所用'):self.check()

    def test_layer_silent_loss(self):
        self.ledger['layers'][-1]['role']='strings'
        with self.assertRaisesRegex(ValueError,'原层核查'):self.check()

    def test_integrated_panel(self):
        p=self.p;take=p/'render'
        export(self.score,take,'preview')
        blind([self.ref,take/'02_audio/wav/mix.wav'],p/'private',0,8,1)
        panel.open_question(p/'private',p/'q','L')
        (p/'one').write_text('fixture first')
        (p/'two').write_text('fixture second')
        panel.open_comparison(p/'private',p/'q',p/'one',p/'r','L')
        identity=dict(listener='L',session='fresh',kind='new-session',audio=True,informed=False,
                      isolated=True,inherited=False,participants=['director'],context='SIMULATED')
        def answer(**options):
            return panel.finish(p/'private',p/'q',p/'one',p/'r',p/'two',identity|options)
        r=self.check(take=take,answer=answer())
        self.assertTrue(r['ok'])
        self.assertEqual(r['decision'],'director-pending')
        for opt in [dict(session='thread-P2'),dict(informed=True),dict(kind='subagent')]:
            with self.assertRaises(ValueError):self.check(take=take,answer=answer(**opt))
        with self.assertRaises(ValueError):self.check(take=take,answer={'mode':'reported'})
