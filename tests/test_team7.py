import sys,unittest,tempfile,wave,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/mimiscore/scripts'))
from band.model import hashobj,sha
from band.fixtures import sample
from band.analysis import blind,check_packet
from band.team import handoff

class Handoff(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.path=Path(t.name)
        for i in (1,2,3):
            with wave.open(str(self.path/f'{i}.wav'),'wb') as f:
                f.setparams((1,2,8000,0,'NONE','NONE'));f.writeframes(bytes([i])*160000)
        self.ref=self.path/'1.wav';self.wav=self.path/'2.wav'
        self.d=sample('A')
        self.p=dict(recording=sha(self.ref),director='D',members=[
            dict(id='D',first='Count in then three entries',owns=['voice','keys'],checks=['lead','bed','kit','bass']),
            dict(id='G',first='A high held answer',owns=['lead','bed'],checks=['keys','voice']),
            dict(id='R',first='Soft strokes under guitar',owns=['kit','bass'],checks=['bed']),
            dict(id='P',first='Same melody twice',parent='G',checks=['lead'],dissent=['p1'])])
        folder=self.path/'packet'
        blind([self.ref,self.wav],folder,1,3,1)
        r=dict(mapping=check_packet(folder),mode='reported',answer='first phrase high',packet=sha(folder/'reveal.json'))
        self.answer=dict(r,recordHash=hashobj(r))
        self.log=dict(master=hashobj(self.d),recording=sha(self.ref),items=[
            dict(key='p1',span=[2,3],question='Attack?',observation='Low then high',
                 alternative='Direct high note',decision='open',action='listen again')])
    def runcheck(self,**kw):
        opts=dict(listener='B',answer=self.answer,take=self.wav,log=self.log);opts.update(kw)
        return handoff(self.ref,self.d,self.p,**opts)
    def test_crosscheck(self):
        r=self.runcheck()
        self.assertEqual(r['unresolved'],['p1'])
        self.assertFalse(r['missingChecks'])
        self.assertEqual(r['blind']['ranges'],[[1,4]])
        self.assertEqual(r['blind']['decision'],'pending')
        self.assertEqual(r['route']['p1'],['P'])
        self.assertNotIn('high held',str(r))
        r=self.runcheck(log=None)
        self.assertEqual(r['unmapped'],['p1'])
    def test_no_invented_independence(self):
        for opt in (dict(listener='P'),dict(take=self.path/'3.wav'),dict(answer=dict(self.answer,answer='altered'))):
            with self.assertRaises(ValueError):self.runcheck(**opt)
        r=self.runcheck(answer=None,take=None,listener=None)
        self.assertIsNone(r['blind'])
        self.assertTrue(r['warnings'])
    def test_ownership_and_parent(self):
        for k,v in [('owns',['keys']),('checks',['unknown']),('parent','P'),('parent','X'),('id','R')]:
            old=copy.deepcopy(self.p)
            self.p['members'][-1][k]=v
            with self.assertRaises(ValueError):self.runcheck()
            self.p=old
    def test_priming(self):
        self.p['members'][1]['first']=self.p['members'][0]['first']
        self.p['members'][0]['checks']=[]
        r=self.runcheck()
        self.assertIn('kit',r['missingChecks'])
        self.assertTrue(r['warnings'])
    def test_repeat_freeze(self):
        old=self.runcheck()
        self.p['members'][0]['first']='rewritten'
        with self.assertRaises(ValueError):self.runcheck(previous=old)

    def test_past_production_sessions_excluded_after_handoffs(self):
        from band.panel import open_question,open_comparison,finish
        self.p['members'][0]['session']='thread-original'
        self.p['members'].append(dict(id='X',session='thread-departed'))
        old=self.runcheck()
        self.p['members'].pop()
        self.p['members'][0]['session']='thread-current'
        second=self.runcheck(previous=old)
        self.assertIn('X',second['priorMembers'])
        q,r=self.path/'q',self.path/'r'
        packet=self.path/'packet'
        first,reply=self.path/'first',self.path/'reply'
        first.write_text('synthetic first',encoding='utf8')
        reply.write_text('synthetic reply',encoding='utf8')
        open_question(packet,q,'B')
        open_comparison(packet,q,first,r,'B')
        def answer(session):
            return finish(packet,q,first,r,reply,dict(listener='B',session=session,kind='new-session',
                participants=['D','G','R','P'],context='synthetic',audio=True,
                inherited=False,informed=False,isolated=True))
        for session in ('THREAD-ORIGINAL','thread-departed','thread-current','X'):
            with self.subTest(session=session),self.assertRaisesRegex(ValueError,'制作成员重合'):
                self.runcheck(previous=second,answer=answer(session))
        self.assertEqual(self.runcheck(previous=second,answer=answer('thread-original-2'))['blind']['listener'],'B')
        with self.assertRaises(ValueError):self.runcheck(previous=second,listener='thread-departed')

    def test_legacy_previous_without_sessions(self):
        previous=self.runcheck()
        previous.pop('memberSessions',None)
        self.assertEqual(self.runcheck(previous=previous)['blind']['listener'],'B')

    def test_late_question_survives_missing_log(self):
        self.log['items'].append(dict(self.log['items'][0],key='late'))
        old=self.runcheck()
        self.log['items'].pop()
        second=self.runcheck(previous=old)
        self.assertEqual(second['unmapped'],['late'])
        third=self.runcheck(previous=second,log=None)
        self.assertEqual(third['unmapped'],['late','p1'])
        self.log['items'].append(dict(self.log['items'][0],key='late',decision='rejected',check='counterexample'))
        self.assertFalse(self.runcheck(previous=third)['unmapped'])
    def test_wrong_recording(self):
        self.p['recording']=sha(self.wav)
        with self.assertRaises(ValueError):self.runcheck()

    def test_clip_beyond_end(self):
        a=copy.deepcopy(self.answer);a.pop('recordHash')
        for item in a['mapping']:item['end']=20
        a['recordHash']=hashobj(a)
        with self.assertRaisesRegex(ValueError,'区间'):self.runcheck(answer=a)
