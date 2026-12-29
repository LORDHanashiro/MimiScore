"""Two-stage listening. All recordings and replies here are synthetic fixtures."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
import wave

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/mimiscore/scripts'))
from band.analysis import blind
from band.model import hashobj, read, sha
from band.panel import open_question, open_comparison, finish, validate_record, validate_sources
from band.team import handoff
from band.fixtures import sample


class Panel(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = p = Path(temp.name)
        files = [p/f'version-PRIVATE-{i}.wav' for i in range(3)]
        for i, f in enumerate(files):
            with wave.open(str(f), 'wb') as stream:
                stream.setparams((1 if i == 1 else 2, 2, 16000, 0, 'NONE', 'NONE'))
                stream.writeframes(bytes([i+1])*18*16000*2*stream.getnchannels())
        self.packet, self.q, self.r = p/'packet', p/'privateQ', p/'privateR'
        self.files = files
        blind(files, self.packet, .25, 17, 1)
        self.identity = dict(listener='L',session='fresh-31',kind='new-session',audio=True,
                             informed=False,inherited=False,isolated=True,participants=['D','thread-D'],
                             context='Checked host prompts. Only anonymous clips and tasks.')
        self.first, self.answer = p/'one.txt',p/'two.txt'
        self.first.write_bytes('原答\r\n第二行'.encode('utf-8-sig'))
        self.answer.write_text('对比意见', encoding='utf8')

    def begin(self):
        open_question(self.packet,self.q,'L')

    def issue(self):
        self.begin()
        open_comparison(self.packet,self.q,self.first,self.r,'L')

    def result(self, **changes):
        return finish(self.packet,self.q,self.first,self.r,self.answer,self.identity|changes)

    def test_two_stages_and_legacy(self):
        self.issue()
        for folder, names in ((self.q,['Q']), (self.r,['R1','R2'])):
            public = folder/'send'
            expected = {f'{label}-{i:02}.wav' for i in (0,1) for label in names}
            self.assertEqual({f.name for f in public.iterdir()}, expected|{'TASK.txt'})
            for name in expected:
                self.assertEqual(sha(public/name),sha(self.packet/'anonymous'/name))
            task = (public/'TASK.txt').read_text(encoding='utf8')
            for secret in ('PRIVATE','privateQ','privateR','第二行','reveal','R1','fresh-31'):
                self.assertNotIn(secret,task)
        record = self.result()
        panel = validate_record(record,['D','thread-D'])
        self.assertEqual(panel['listener'],'L')
        self.assertEqual(panel['session'],'fresh-31')
        self.assertIs(panel['independent'], True)
        self.assertEqual(panel['reasons'],[])
        self.assertEqual(panel['firstHash'],sha(self.first))
        self.assertEqual(panel['first'],'原答\r\n第二行')
        self.assertEqual(record['answer'],'对比意见')
        self.assertEqual(record['recordHash'],hashobj({k:v for k,v in record.items() if k!='recordHash'}))
        self.assertEqual(record['packet'],sha(self.packet/'reveal.json'))
        self.assertEqual(record['mapping'],read(self.packet/'reveal.json'))
        self.assertEqual(record['decision'],'pending')
        self.assertIs(record['spatial'],False)
        d=sample('A')
        plan=dict(recording=sha(self.files[0]),director='D',members=[
            dict(id='D',first='Initial hearing',owns=[t['id'] for t in d['tracks']])])
        report=handoff(self.files[0],d,plan,listener='L',answer=record,take=self.files[1])
        self.assertEqual(report['blind']['ranges'],[[.25,17.25]])
        self.assertEqual(self.result(),record)

    def test_no_first_or_wrong_listener_no_release(self):
        self.begin()
        self.first.write_bytes(b'  ')
        with self.assertRaises(ValueError):
            open_comparison(self.packet,self.q,self.first,self.r,'L')
        self.first.write_bytes(b'first')
        with self.assertRaises(ValueError):
            open_comparison(self.packet,self.q,self.first,self.r,'X')
        with self.assertRaises(ValueError):
            open_comparison(self.packet,self.q,self.first,self.q/'send'/'leak','L')
        self.assertFalse(self.r.exists())
        open_comparison(self.packet,self.q,self.first,self.r,'L')
        self.first.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            open_comparison(self.packet,self.q,self.first,self.work/'another','L')
        self.assertFalse((self.work/'another'/'send').exists())
        with self.assertRaises(ValueError):
            self.result()

    def test_detect_tampering_and_added_files(self):
        self.issue()
        for file in (self.first, self.packet/'reveal.json', self.packet/'anonymous'/'Q-00.wav',
                     self.q/'receipt.json', self.q/'commit.json', self.q/'send'/'Q-00.wav',
                     self.r/'receipt.json',self.r/'send'/'TASK.txt',self.r/'send'/'R2-01.wav'):
            old=file.read_bytes()
            with self.subTest(name=file.name), self.assertRaises(ValueError):
                file.write_bytes(old+b' ')
                self.result()
            file.write_bytes(old)
        for folder in (self.packet/'anonymous',self.q/'send',self.r/'send'):
            extra=folder/'version.txt'
            extra.write_text('leak',encoding='utf8')
            with self.assertRaises(ValueError):
                self.result()
            extra.unlink()
        with self.assertRaises(ValueError):
            self.result(listener='X')

    def test_no_hidden_metadata(self):
        file=self.packet/'anonymous'/'R1-00.wav'
        file.write_bytes(file.read_bytes()+b'PRIVATE')
        reveal=self.packet/'reveal.json'
        rows=read(reveal)
        rows[1]['clips'][file.name]=sha(file)
        reveal.write_text(json.dumps(rows),encoding='utf8')
        with self.assertRaises(ValueError):
            self.begin()

    def test_reply_outside_questions_and_no_task_copies(self):
        self.begin()
        task=self.q/'send'/'TASK.txt'
        self.first.write_bytes(task.read_text(encoding='utf8').replace('\n',' \r\n').encode('utf-8-sig'))
        for bad in (task,self.packet/'reveal.json',self.q/'receipt.json',self.first):
            with self.subTest(bad=bad.name), self.assertRaises(ValueError):
                open_comparison(self.packet,self.q,bad,self.r,'L')
        self.first.write_bytes('听见\r\n强拍'.encode())
        open_comparison(self.packet,self.q,self.first,self.r,'L')
        rtask=self.r/'send'/'TASK.txt'
        original=self.result()
        self.answer.write_bytes(rtask.read_bytes())
        for bad in (task,rtask,self.r/'receipt.json',self.q/'commit.json',self.packet/'reveal.json',self.answer):
            with self.subTest(bad=bad.name), self.assertRaises(ValueError):
                finish(self.packet,self.q,self.first,self.r,bad,self.identity)
        original['answer']=rtask.read_text(encoding='utf8')
        original['panel']['answerHash']=sha(rtask)
        original['recordHash']=hashobj({k:v for k,v in original.items() if k!='recordHash'})
        with self.assertRaises(ValueError):
            validate_record(original,['D','thread-D'])
        self.answer.write_bytes(' 听 见\n 强\t拍 '.encode())
        self.assertFalse(self.result()['panel']['independent'])

    def test_rehashing_replaced_pcm_cannot_rebind_sources(self):
        reveal=self.packet/'reveal.json'
        before=reveal.read_bytes()
        for index in (0,2):
            rows=json.loads(before)
            row=rows[index]
            name=sorted(row['clips'])[-1]
            wav=self.packet/'anonymous'/name
            data=wav.read_bytes()
            wav.write_bytes(data[:44]+bytes(len(data)-44))
            row['clips'][name]=sha(wav)
            reveal.write_text(json.dumps(rows),encoding='utf8')
            self.q,self.r=self.work/f'q{index}',self.work/f'r{index}'
            self.issue()
            record=self.result()
            validate_record(record,['D','thread-D'])
            chosen=next(f for f in self.files if sha(f)==rows[2]['sha256'])
            with self.subTest(row=index), self.assertRaises(ValueError):
                validate_sources(record,self.files[0],chosen)
            d=sample('A')
            plan=dict(recording=sha(self.files[0]),director='D',members=[
                dict(id='D',first='Initial hearing',owns=[t['id'] for t in d['tracks']])])
            with self.assertRaisesRegex(ValueError,'重建'):
                handoff(self.files[0],d,plan,listener='L',answer=record,take=chosen)
            if index==2:
                other=next(f for f in self.files if sha(f)==rows[1]['sha256'])
                self.assertEqual(validate_sources(record,self.files[0],other),['Q','R1'])
            wav.write_bytes(data)
            reveal.write_bytes(before)

    def test_source_gains_lengths_and_duplicate_takes(self):
        packet=self.work/'duplicates'
        ref,take,other=self.files
        blind([ref,take,take],packet,.25,17,1)
        record=dict(mapping=read(packet/'reveal.json'))
        self.assertEqual(validate_sources(record,ref,take),['Q','R1','R2'])
        for original,candidate in ((ref,other),(other,take),(ref,ref)):
            with self.assertRaises(ValueError):
                validate_sources(record,original,candidate)
        for index,key in ((0,'gain'),(2,'gain'),(1,'end'),(2,'channels')):
            bad=copy.deepcopy(record)
            bad['mapping'][index][key]+=1/16000 if key=='end' else 1
            with self.subTest(row=index,key=key), self.assertRaises(ValueError):
                validate_sources(bad,ref,take)

    def test_resampled_lengths(self):
        files=[]
        for rate in (8000,11025,44100):
            f=self.work/f'{rate}.wav'
            with wave.open(str(f), 'wb') as stream:
                stream.setparams((1,2,rate,0,'NONE','NONE'))
                stream.writeframes(bytes([2])*2*rate)
            files.append(f)
        for i in (1,2):
            packet=self.work/f'rate{i}'
            blind([files[0],files[i]],packet,.123,6243/16000,1)
            record=dict(mapping=read(packet/'reveal.json'))
            self.assertEqual(validate_sources(record,files[0],files[i]),['Q','R1'])

    def test_downgrade(self):
        self.issue()
        for change in (dict(kind='subagent'),dict(inherited=True),dict(informed=True),dict(isolated=False),
                       dict(session=''),dict(context='  '),dict(participants=['l']),dict(participants=['FRESH-31']),
                       dict(participants=[]),dict(audio=False),dict(inherited=0),dict(inherited=None),
                       dict(audio='true'),dict(kind='unknown'),dict(subagent=True)):
            with self.subTest(change=change):
                record=self.result(**change)
                self.assertIs(record['panel']['independent'],False)
                self.assertTrue(record['panel']['reasons'])
                if change.get('audio',True) is not True:
                    self.assertEqual(record['mode'],'unavailable')
                with self.assertRaises(ValueError):
                    validate_record(record,['D','thread-D'])
        self.assertTrue(validate_record(self.result(kind='human'),['D','thread-D']))

    def test_live_roster_and_rebinding(self):
        self.issue()
        record=self.result()
        for roster in (['l'],['Ｌ'],['fresh-31'],['Fresh-31'],[None],[''],[],None):
            with self.subTest(roster=roster), self.assertRaises(ValueError):
                validate_record(record,roster)
        for key,value in (('listener','X'),('session','other'),('first','changed'),('firstHash','a'*64),
                          ('independent',1),('reasons',['unknown'])):
            bad=copy.deepcopy(record)
            bad['panel'][key]=value
            bad['recordHash']=hashobj({k:v for k,v in bad.items() if k!='recordHash'})
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_record(bad,['D','thread-D'])
        for key,value in (('decision','passed'),('mode','unavailable'),('answer','changed'),
                          ('packet','a'*64),('mapping',record['mapping'][::-1])):
            bad=dict(record)
            bad[key]=value
            bad['recordHash']=hashobj({k:v for k,v in bad.items() if k!='recordHash'})
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_record(bad,['D','thread-D'])
        for bad in (None,{},dict(record,panel=None),dict(record,recordHash=None)):
            with self.assertRaises(ValueError):
                validate_record(bad,['D','thread-D'])

    def test_identity_and_status_are_bound(self):
        self.issue()
        record=self.result(informed=True)
        record['panel']['identity']['informed']=False
        record['panel'].update(independent=True,reasons=[])
        record['recordHash']=hashobj({k:v for k,v in record.items() if k!='recordHash'})
        with self.assertRaises(ValueError):
            validate_record(record,['D','thread-D'])
        record=self.result()
        record['panel']['identity']['session']=record['panel']['session']='another'
        record['recordHash']=hashobj({k:v for k,v in record.items() if k!='recordHash'})
        with self.assertRaises(ValueError):
            validate_record(record,['D','thread-D'])
        self.answer.write_bytes(self.first.read_bytes())
        self.assertFalse(self.result()['panel']['independent'])
        self.answer.unlink()
        with self.assertRaises(ValueError):
            self.result()

    def test_missing_or_changed_mapping_before_r(self):
        self.begin()
        reveal=self.packet/'reveal.json'
        data=read(reveal)
        data[1]['sha256']='b'*64
        reveal.write_text(json.dumps(data),encoding='utf8')
        with self.assertRaises(ValueError):
            open_comparison(self.packet,self.q,self.first,self.r,'L')
        reveal.unlink()
        with self.assertRaises(ValueError):
            open_comparison(self.packet,self.q,self.first,self.r,'L')
        self.assertFalse(self.r.exists())

    def test_different_question_same_packet(self):
        self.issue()
        another=self.work/'another'
        open_question(self.packet,another,'L')
        (another/'commit.json').write_bytes((self.q/'commit.json').read_bytes())
        with self.assertRaises(ValueError):
            finish(self.packet,another,self.first,self.r,self.answer,self.identity)
