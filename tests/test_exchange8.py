"""Synthetic music handoffs, independent of a score, runtime plugins and network."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'skills/mimiscore/scripts'))
from band.exchange import submit, review, ensure_report_path


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def ref(r):
    return dict(rev=r['rev'], recordHash=r['recordHash'])


def rewrite(path, change):
    obj = json.loads(path.read_bytes())
    del obj['recordHash']
    change(obj)
    obj['recordHash'] = hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    path.write_bytes((json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=1)+'\n').encode())


class Exchange(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.m = dict(run='take1', recording='a'*64, owners=dict(grid='T', gtr='G'),
                      requires=dict(gtr=['grid']))
        self.t = self.send('grid')
        self.g = self.send('gtr', inputs=dict(grid=ref(self.t)), dissent=['bend-08'])

    def send(self, task, rev=1, name=None, **extra):
        folder = Path('exchange/take1')/task
        name = name or 'r'+str(rev)
        payload = folder/'data'/(name+'.txt')
        (self.root/payload).parent.mkdir(parents=True, exist_ok=True)
        with (self.root/payload).open('x', encoding='utf8') as f:
            f.write(task+' '+str(rev)+' 第八小节')
        spec = dict(run=self.m['run'], recording=self.m['recording'], author=self.m['owners'][task],
                    task=task, rev=rev, next='复听推弦到位时刻')
        return submit(self.root, spec | extra, payload, folder/(name+'.json'))

    def check(self, *errors):
        r = review(self.root, self.m)
        self.assertEqual(bool(errors), not r['ok'], r)
        if errors:
            self.assertEqual({}, r['selected'])
            for detail in errors:
                self.assertIn(detail, ' '.join(r['errors']))
        return r

    def test_bind_and_never_overwrite(self):
        report = self.check()
        g = report['selected']['gtr']
        self.assertEqual(g['file'], 'exchange/take1/gtr/r1.json')
        p = self.root/g['file']
        self.assertEqual(g['sha256'], digest(p))
        self.assertEqual(g['payloadHash'], digest(self.root/g['payload']))
        self.assertEqual(g['recordHash'], self.g['recordHash'])
        spec = dict(task='gtr', author='G', rev=1, next='再听',
                    recording=self.m['recording'], run='take1')
        with self.assertRaises((FileExistsError, ValueError)):
            submit(self.root, spec, self.root/g['payload'], p)
        self.assertEqual(g['sha256'], digest(p))
        self.assertEqual(report, self.check())

    def test_update_requires_explicit_relisten_and_keeps_dissent(self):
        t2 = self.send('grid', 2, previous=self.t['recordHash'])
        self.check('gtr', 'grid', '过期')
        self.send('gtr', 2, previous=self.g['recordHash'], inputs=dict(grid=ref(t2)))
        r = self.check()
        self.assertEqual(2, r['selected']['gtr']['rev'])
        self.assertEqual(['bend-08'], r['unresolved'])

    def test_input_omission_and_digest(self):
        self.send('gtr', 2, previous=self.g['recordHash'])
        self.check('gtr', 'grid')
        self.m.pop('requires')
        self.check('gtr', 'grid')

    def test_reference_same_rev_wrong_hash(self):
        self.send('gtr', 2, previous=self.g['recordHash'],
                  inputs=dict(grid=dict(rev=1, recordHash='c'*64)))
        self.check('gtr', 'grid', 'recordHash')

    def test_damage_at_head_or_in_history_blocks_all(self):
        t2 = self.send('grid', 2, previous=self.t['recordHash'])
        self.send('gtr', 2, previous=self.g['recordHash'], inputs=dict(grid=ref(t2)))
        self.check()
        for record in (self.t, t2):
            path = self.root/record['payload']
            data = path.read_bytes()
            path.write_bytes(b'wrong')
            self.check(record['payload'], 'payloadHash')
            path.write_bytes(data)
        self.check()

    def test_wrong_round_author_and_source(self):
        self.send('grid', 2, previous=self.t['recordHash'], run='take2')
        self.send('gtr', 2, previous=self.g['recordHash'], recording='b'*64)
        self.send('grid', 3, previous='a'*64, author='G')
        self.check('grid/r2.json', 'run', 'gtr/r2.json', 'recording', 'grid/r3.json', 'author')

    def test_conflict_and_gap(self):
        self.send('grid', name='copy')
        self.send('gtr', 3, previous=self.g['recordHash'])
        self.check('copy.json', 'r1.json', '冲突', 'gtr', '缺')

    def test_bad_previous_is_not_a_valid_successor(self):
        self.send('gtr', 2, previous=self.t['recordHash'], inputs=dict(grid=ref(self.t)))
        self.check('gtr/r2.json', 'previous')

    def test_broken_latest_needs_explicit_repair(self):
        path = 'exchange/take1/gtr/r2.json'
        p = self.root/path
        p.write_bytes(b'{"rev": 2,')
        self.check(path)
        r = self.send('gtr', 2, name='r2b', previous=self.g['recordHash'],
                      inputs=dict(grid=ref(self.t)), replaces={path:digest(p)})
        self.check(path)
        self.m['returns'] = {path:dict(sha256=digest(p), repair=r['recordHash'], reason='断写')}
        self.assertEqual(2, self.check()['selected']['gtr']['rev'])
        p.write_bytes(b'changed again')
        self.check(path)

    def test_checkpoint_detects_deleted_head(self):
        new = self.send('gtr', 2, previous=self.g['recordHash'], inputs=dict(grid=ref(self.t)))
        self.m['pins'] = dict(gtr=ref(new))
        self.check()
        (self.root/'exchange/take1/gtr/r2.json').unlink()
        (self.root/new['payload']).unlink()
        self.check('gtr', 'pins')

    def test_bad_schema_unreadable_and_disguised_files(self):
        for candidate in [b'null', b'{}', b'{"task": "gtr", "task":"grid"}', b'\xff']:
            (self.root/'exchange/take1/gtr/other.json').write_bytes(candidate)
            self.check('gtr/other.json')
        (self.root/'exchange/take1/grid/r1.json').rename(self.root/'exchange/take1/grid/r1.old')
        self.check('grid/r1.old')

    def test_paths_and_malformed_manifest(self):
        folder = 'exchange/take1/grid/'
        for unsafe in ('../other', '.bt/file', folder+'report.json', folder+'data/snapshot.json'):
            with self.assertRaises(ValueError):
                ensure_report_path(self.root, self.m, Path(unsafe))
        ensure_report_path(self.root, self.m, self.root/'checks/check01.json')
        ensure_report_path(self.root, self.m, Path('exchange/take1/review.json'))
        for path in ('../grid', '.bt', 'exchange/take1/grid', 'exchange/take1/GRID/data', 'Z:outside'):
            self.m['folders'] = {'gtr':path}
            self.assertFalse(review(self.root, self.m)['ok'], path)
        for bad in (None, {}, dict(self.m, run='..'), dict(self.m, owners=[])):
            self.assertFalse(review(self.root, bad)['ok'])
            self.assertEqual(ensure_report_path(self.root, bad, Path('fail.json')), self.root/'fail.json')

    def test_cross_directory_submit(self):
        spec = dict(task='gtr', author='G', rev=2, next='复听',
                    previous=self.g['recordHash'], recording=self.m['recording'], run='take1')
        out = self.root/'exchange/take1/gtr/r2.json'
        with self.assertRaises(ValueError):
            submit(self.root, spec, Path(self.t['payload']), out)
        self.assertFalse(out.exists())

    def test_hardlink(self):
        try:
            os.link(self.root/self.t['payload'], self.root/'linked.txt')
        except OSError as e:
            self.skipTest(str(e))
        self.check(self.t['payload'])

    def test_receipt_cannot_retarget_sibling_payload(self):
        path = self.root/'exchange/take1/grid/r1.json'
        rewrite(path, lambda obj:obj.update(payload=self.g['payload'], payloadHash=self.g['payloadHash']))
        self.check('grid/r1.json', 'payload')

    def test_manifest_requires_even_first_input_and_custom_folders(self):
        self.m['requires']['grid'] = ['gtr']
        self.check('grid/r1.json', 'gtr')
        self.m['requires']['grid'] = []
        self.m['folders'] = {'grid':'exchange/take1/grid', 'gtr':'exchange/take1/gtr'}
        self.check()
        self.m['folders']['gtr'] = '私有提案/吉他'
        with self.assertRaises(ValueError):
            ensure_report_path(self.root, self.m, Path('私有提案/吉他/a.json'))
        self.check('gtr')

    def test_receipt_missing_fields_and_noncanonical_bytes(self):
        p = self.root/'exchange/take1/grid/r1.json'
        good = p.read_bytes()
        p.write_bytes(good.replace(b'"rev": 1', b'"rev": 3'))
        self.check('grid/r1.json', 'recordHash')
        for key in ('previous','inputs','dissent','replaces'):
            p.write_bytes(good)
            rewrite(p, lambda obj:obj.pop(key))
            self.check('grid/r1.json', key)
        p.write_bytes(good.replace(b'\n', b'\r\n'))
        self.check('grid/r1.json', '字节')

    def test_resolving_a_collision_keeps_original_dissent(self):
        self.send('gtr', name='other', inputs=dict(grid=ref(self.t)), dissent=['palm-09'])
        first, second = ('exchange/take1/gtr/'+n+'.json' for n in ('r1','other'))
        bad = {p:digest(self.root/p) for p in (first, second)}
        repair = self.send('gtr', name='relistened', inputs=dict(grid=ref(self.t)), replaces=bad)
        self.m['returns'] = {p:dict(sha256=h, repair=repair['recordHash'], reason='两份初答冲突')
                             for p,h in bad.items()}
        self.assertEqual(self.check()['unresolved'], ['bend-08', 'palm-09'])
        self.m['returns'][first]['repair'] = 'f'*64
        self.check('relistened.json', first)

    def test_repair_cannot_collapse_two_revisions(self):
        self.send('gtr', 2, previous=self.g['recordHash'], inputs=dict(grid=ref(self.t)))
        self.assertEqual(2, self.check()['selected']['gtr']['rev'])
        bad = {p:digest(self.root/p) for p in ('exchange/take1/gtr/r1.json', 'exchange/take1/gtr/r2.json')}
        repair = self.send('gtr', name='repair', inputs=dict(grid=ref(self.t)), replaces=bad)
        self.m['returns'] = {p:dict(sha256=h, repair=repair['recordHash'], reason='返工')
                             for p,h in bad.items()}
        self.check('r2.json', 'rev2', 'rev1')

    def test_rev_of_another_round_does_not_block_repair(self):
        self.send('gtr', 9, name='foreign', run='take0', previous='a'*64)
        name = 'exchange/take1/gtr/foreign.json'
        h = digest(self.root/name)
        repair = self.send('gtr', 2, previous=self.g['recordHash'], inputs=dict(grid=ref(self.t)),
                           replaces={name:h})
        self.m['returns'] = {name:dict(sha256=h, repair=repair['recordHash'], reason='误放其他轮次')}
        self.assertEqual(2, self.check()['selected']['gtr']['rev'])
