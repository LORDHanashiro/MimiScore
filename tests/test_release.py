"""Fake credentials and paths are built at runtime; no real data is used."""
import json,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import release
class Packaging(unittest.TestCase):
    def test_mimiscore_package_identity(self):
        _, shared, info = release.load()
        self.assertEqual(info['name'], 'mimiscore')
        self.assertEqual(info['interface']['displayName'], 'MimiScore')
        plugin = release.plugin_files(shared)
        market = json.loads(plugin['.agents/plugins/marketplace.json'])
        self.assertEqual(market['name'], 'mimiscore-local')
        self.assertEqual(market['plugins'][0]['name'], info['name'])
        root = market['plugins'][0]['source']['path'].removeprefix('./') + '/'
        path = root + 'skills/mimiscore/'
        self.assertIn('name: mimiscore\n', plugin[path+'SKILL.md'].decode().replace('\r\n','\n'))
        agent = plugin[path+'agents/openai.yaml'].decode()
        self.assertIn('display_name: "MimiScore"', agent)
        self.assertIn('$mimiscore ', agent)
        self.assertIn('mimiscore@mimiscore-local', shared['README.md'].decode())
        self.assertIn(path+'SKILL.md', plugin['TRIAL.md'].decode())
        self.assertIn(path+'environment/windows-x64.lock.json', plugin['NOTICES.md'].decode())
        for script in ('mimiscore.ps1','bt.ps1','environment/setup.ps1'):
            self.assertTrue(plugin[path+script].startswith(b'\xef\xbb\xbf'))
        self.assertIn(path+'scripts/mimiscore.py', plugin)
        self.assertIn(b'MimiScore/', plugin[path+'environment/setup.ps1'])
        for name, data in plugin.items():
            for legacy in ('band'+'transcriber', 'band-'+'transcriber', 'band-'+'transcription', 'band-'+'local'):
                self.assertNotIn(legacy, name.lower())
                self.assertNotIn(legacy.encode(), data.lower(), name)

    def test_license_and_pdf_distribution(self):
        files, shared, info = release.load()
        plugin = release.plugin_files(shared)
        license_text = files['LICENSE'].decode()
        self.assertLess(license_text.index('Personal Non-Commercial'), license_text.index('个人非商业'))
        self.assertEqual(plugin['plugins/mimiscore/LICENSE'], files['LICENSE'])
        for view in (shared, plugin):
            self.assertEqual(view['LICENSE'], files['LICENSE'])
            for label in ('README.md', 'TRIAL.md', 'NOTICES.md'):
                self.assertIn(b'(LICENSE)', view[label])
        for label in ('SKILL.md', 'mimiscore.ps1', 'scripts/mimiscore.py', 'environment/setup.ps1'):
            text = shared[release.PREFIX+label].decode('utf-8-sig')
            self.assertLess(text.index('personal, non-commercial'), text.index('仅限个人非商业'))
        spec = json.loads(shared[release.PREFIX+'environment/windows-x64.lock.json'])
        packages = {item['name'].lower() for item in spec['packages']}
        self.assertTrue({'pypdf', 'pypdfium2', 'fonttools'} <= packages)
        self.assertNotIn('pymupdf', packages)
        for name, data in shared.items():
            if name.endswith(('.py', '.ps1', '.json')):
                for removed in (b'pymupdf', b'import fitz', b'from fitz'):
                    self.assertNotIn(removed, data.lower(), name)

    def test_version_and_package_views(self):
        files,shared,info=release.load()
        plugin=release.plugin_files(shared)
        for layout in (files,shared,plugin):
            release.check_links(layout)
        missing=dict(plugin)
        del missing['plugins/mimiscore/README.md']
        with self.assertRaisesRegex(ValueError,'broken link'):
            release.check_links(missing)
        self.assertEqual(plugin['plugins/mimiscore/.codex-plugin/plugin.json'],shared['plugin.json'])
        for name,data in shared.items():
            self.assertEqual(plugin['plugins/mimiscore/'+name],data)
        for v in ('1.1.0','1.0.0-rc.8'):
            self.assertIsNotNone(release.VERSION_PATTERN.fullmatch(v))
        for v in ('1.1','01.0.0','1.0.0-rc.x','v1.1.0','1.1.0/../bad'):
            self.assertIsNone(release.VERSION_PATTERN.fullmatch(v))

    def test_multimodal_requirements_reach_people_and_agents(self):
        _,shared,info=release.load()
        plugin=release.plugin_files(shared)
        skill=shared[release.PREFIX+'SKILL.md'].decode().split('---',2)
        prompt=shared[release.PREFIX+'agents/openai.yaml'].decode().splitlines()
        manifest=json.loads(plugin['plugins/mimiscore/.codex-plugin/plugin.json'])
        self.assertEqual(manifest,info)
        for text in (shared['README.md'].decode()[:400],plugin['README.md'].decode(),
                     shared['TRIAL.md'].decode().split('> ',1)[1].splitlines()[0],
                     skill[1],skill[2][:400],manifest['description'],
                     manifest['interface']['shortDescription'],manifest['interface']['defaultPrompt'][0],
                     *(next(s for s in prompt if s.strip().startswith(key))
                       for key in ('short_description:', 'default_prompt:'))):
            with self.subTest(entry=text[:35]):
                for term in ('必须','多模态 AI','听音频','看图像','推荐','Codex','GPT-6.3 Astra'):
                    self.assertIn(term,text)
        for guide in (shared['README.md'],shared['TRIAL.md'],plugin['README.md'],shared[release.PREFIX+'SKILL.md']):
            self.assertIn('开发者使用 Codex 中的 GPT-6.3 Astra',guide.decode())
        self.assertIn('暂停',skill[2])
        self.assertIn('已确认母稿',skill[2])

    def test_credential_shapes(self):
        for prefix in ['github'+'_pat_', 'gh'+'o_', 'Bear'+'er ', '"secret": "']:
            with self.assertRaises(ValueError):
                release.scan('example.txt',(prefix+'x'*30).encode())
        with self.assertRaises(ValueError):
            release.scan('example.txt',('https:'+'//name'+':hidden'+'@example.org').encode())
    def test_source(self):
        files,common,info=release.load()
        self.assertTrue(set(common)<set(files))
        self.assertEqual(info['name'],'mimiscore')
    def test_reference_workflow_is_portable(self):
        _,common,_=release.load()
        folder=release.PREFIX
        self.assertIn('references/research.md',common[folder+'SKILL.md'].decode())
        self.assertIn('上网检索',common['TRIAL.md'].decode())
        guide=common[folder+'references/research.md'].decode()
        for term in ('整份可用','局部可用','仅供线索','弃用','待核','原混','同源','references.tsv'):
            self.assertIn(term,guide)
        rows=common[folder+'references/references.tsv'].decode().splitlines()
        self.assertEqual(len(rows),1)
        self.assertTrue({'来源','独立审查证据','处理结论','使用条件'}<=set(rows[0].split('\t')))
    def test_privacy(self):
        for s in ['Z'+':\\'+'Users\\Example\\private','sk'+'-'+'x'*32,'password'+'=dummy-secret','05_'+'Work/example']:
            with self.subTest(probe=s[:2]), self.assertRaises(ValueError):
                release.scan('fixture.txt',s.encode())
        release.scan('fixture.txt',b'no credentials')
