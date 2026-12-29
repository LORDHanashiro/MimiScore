"""Build deterministic Windows, Codex Plugin and Source ZIPs from approved text."""
from pathlib import Path
import hashlib
import json
import posixpath
import re
import sys
import zipfile

BASE = Path(__file__).resolve().parent
PREFIX = 'skills/mimiscore/'
NAME = 'mimiscore'
NUMBER = r'(?:0|[1-9][0-9]*)'
VERSION_PATTERN = re.compile(rf'{NUMBER}\.{NUMBER}\.{NUMBER}(?:-rc\.{NUMBER})?')

# A new file must be reviewed before it enters the distribution.
GUIDES = """commands crew exchange hearing inputs layers layout observations
            panel phrases print research score session team""".split()
MODULES = """actions analysis bandscribe bundle crew disputes exchange fetch fixtures
             gpif intake layers listen_queue model notation notation_xml observer panel pdf_proof pdf_publish
             pipeline playback_check relisten render review stems team""".split()
TESTS = """actions7 audio crew8 evidence6 exchange8 fetch gp gp4 gp5 gp6 gp7 intake
           integrity layers8 panel8 paper7 pdf5 pdf6 print4 release review sound4
           sound5 sound6 sound7 stems team7 xml5 xml6""".split()


def approved_files():
    runtime = [
        'SKILL.md', 'mimiscore.ps1', 'bt.ps1', 'agents/openai.yaml', 'scripts/mimiscore.py',
        'environment/prepare.py', 'environment/README.md', 'environment/setup.ps1',
        'environment/windows-x64.lock.json', 'references/references.tsv', 'references/coverage.tsv',
        *(f'references/{s}.md' for s in GUIDES),
        *(f'scripts/band/{s}.py' for s in MODULES),
        *(f'scripts/band/{s}.cjs' for s in ('gp', 'gp-container', 'gp-plan', 'intake')),
    ]
    shared = {'LICENSE', 'README.md', 'TRIAL.md', 'NOTICES.md', 'plugin.json', *(PREFIX+p for p in runtime)}
    source = {'release.py', 'MAINTAIN.md', '.gitignore', '.gitattributes',
              *(f'tests/test_{s}.py' for s in TESTS)}
    return shared, source


def check(test, msg):
    if not test:
        raise ValueError(msg)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2)+'\n').encode('utf8')


def scan(name,b):
    t=b.decode('utf-8-sig')
    check('\0' not in t and len(b)<250000,'opaque file '+name)
    patterns=[r'(?i)\b[a-z]:[\\/]',r'(?i)(?:/Us'+r'ers/|/ho'+r'me/|(?<![\w\\])\\\\[A-Za-z0-9_-]{2,}\\[A-Za-z0-9_-]+\\)',r'(?i)\b(?:sk|ghp|xoxb)[-_][A-Za-z0-9_-]{12,}',
       r'(?i)(?:password|api[_-]?key|authorization|token)\s*[:=]\s*["\x27]?[^\s"\x27]{6,}',
       r'(?i)BEGIN [\w ]*PRIVATE KEY',r'(?i)[?&](?:signature|access_token|auth|token|key)=',r'\b(?:01[_]Inbox|02[_]Projects|05[_]Work|03[_]Runs)\b']
    patterns.extend([r'(?i)\b(?:github_pat_|gh[ousr]_)[a-z0-9_]{20,}',
                     r'(?i)https?://[^/\s@]+:[^/\s@]+@',
                     r'(?i)\bBearer\s+[A-Za-z0-9._~-]{16,}',
                     r'(?i)["\x27](?:token|password|api[_-]?key|secret)["\x27]\s*:\s*["\x27][\w./+_-]{12,}'])
    for p in patterns:check(not re.search(p,t),'release blocked: private material in '+name)


def check_links(files):
    for name, data in files.items():
        if not name.endswith('.md'):
            continue
        for link in re.findall(r'\]\(([^)]+)\)', data.decode('utf-8-sig')):
            if link.startswith(('https://','#')):
                continue
            path = posixpath.normpath(posixpath.join(posixpath.dirname(name), link.split('#')[0]))
            check(path in files, f'broken link in {name}: {link}')


def load(base=BASE):
    shared, source = approved_files()
    allowed = shared | source
    for f in base.rglob('*'):
        name = f.relative_to(base).as_posix()
        if name.split('/')[0] == '.git':
            continue
        check(not f.is_symlink() and not (getattr(f.lstat(),'st_file_attributes',0)&1024), 'link '+name)
        if f.is_file():
            check(name in allowed, 'unlisted file, exclude or audit first: '+name)
    files = {n:(base/n).read_bytes() for n in sorted(allowed)}
    for name, data in files.items():
        scan(name, data)
    info = json.loads(files['plugin.json'])
    v = info['version']
    check(VERSION_PATTERN.fullmatch(v), 'expected X.Y.Z or X.Y.Z-rc.N')
    check(info['name'] == NAME and info['skills'] == './skills/', 'plugin identity or skill path mismatch')
    code = files[PREFIX+'scripts/band/pipeline.py'].decode()
    check(re.findall(r"^VERSION='([^']+)'$", code, re.M) == [v], 'version mismatch')
    check(files['README.md'].decode('utf-8-sig').splitlines()[0] == '# MimiScore '+v,
          'update the release title first')
    check_links(files)
    return files, {n:files[n] for n in sorted(shared)}, info


def plugin_files(shared):
    root = f'plugins/{NAME}/'
    market = {'name':'mimiscore-local','interface':{'displayName':'MimiScore Local'},
              'plugins':[{'name':NAME,'source':{'source':'local','path':'./plugins/'+NAME},
                          'policy':{'installation':'AVAILABLE','authentication':'ON_INSTALL'},
                          'category':'Productivity'}]}
    files = {root+k:data for k,data in shared.items()}
    files['.agents/plugins/marketplace.json'] = encoded(market)
    files[root+'.codex-plugin/plugin.json'] = shared['plugin.json']
    # The marketplace root has no skills/ folder. Link to the actual package.
    files['LICENSE'] = shared['LICENSE']
    files['README.md'] = (
        '# MimiScore Plugin '+json.loads(shared['plugin.json'])['version']+'\n\n'
        'Free for personal, non-commercial use only. [License](LICENSE) · [Notices](NOTICES.md)\n\n'
        'Full transcription requires a multimodal AI that can hear audio and see images. '
        'We developed and recommend MimiScore with GPT-6.3 Astra in Codex.\n\n'
        f'Run the local marketplace commands in the [guide]({root}README.md) from this folder. '
        f'Keep it in place. For the [trial]({root}TRIAL.md), start in `{root}`.\n\n'
        '仅限个人非商业用途免费使用。[许可](LICENSE) · [声明](NOTICES.md)\n\n'
        '开发者使用 Codex 中的 GPT-6.3 Astra 开发本项目。推荐在 Codex 中选择同款模型。\n\n'
        '**完整扒谱必须使用能直接听音频、看图像的多模态 AI。** 安装插件不会增加模型的输入能力。\n\n'
        f'先读[使用说明]({root}README.md)和[分发边界]({root}NOTICES.md)。\n\n'
        '安装本地市场时，在本文件所在目录运行说明中的 codex plugin 命令。保留本目录。\n\n'
        f'直接试用请先进入 `{root}`，再按[独立试用说明]({root}TRIAL.md)操作。\n'
    ).encode('utf8')
    for name in ('TRIAL.md','NOTICES.md'):
        files[name] = shared[name].replace(PREFIX.encode(), (root+PREFIX).encode())
    return files


def write(path, files, folder):
    listing = {folder+'/'+name:b for name,b in sorted(files.items())}
    with zipfile.ZipFile(path, 'x') as z:
        for n,b in listing.items():
            entry = zipfile.ZipInfo(n,(2026,1,1,0,0,0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            z.writestr(entry,b,compress_type=zipfile.ZIP_STORED)
    with zipfile.ZipFile(path) as z:
        check(z.namelist()==list(listing) and all(z.read(n)==b for n,b in listing.items()),'archive mismatch')
    return {'sha256':digest(path.read_bytes()),'bytes':path.stat().st_size,'files':len(files)}


def build(out):
    files, shared, info = load()
    v = info['version']
    variants = {'Windows':shared, 'Plugin':plugin_files(shared), 'Source':files}
    for content in variants.values():
        check_links(content)
        for name, data in content.items():
            scan(name, data)
    out = out.resolve()
    check(not out.is_relative_to(BASE), 'build outside source')
    out.mkdir(parents=True,exist_ok=False)
    report = {'product':info['interface']['displayName'],'version':v,'status':'candidate' if '-rc.' in v else 'local',
              'license':'MimiScore Personal Non-Commercial License 1.0',
              'shared':{k:digest(b) for k,b in shared.items()},'archives':{}}
    for label,content in variants.items():
        stem = 'MimiScore-'+label+'-'+v
        report['archives'][stem+'.zip'] = write(out/(stem+'.zip'), content, stem)
    (out/'inventory.json').write_bytes(encoded(report))
    sums = ''.join(x['sha256']+'  '+k+'\n' for k,x in report['archives'].items())
    (out/'SHA256SUMS.txt').write_bytes(sums.encode())
    print(json.dumps(report['archives'],indent=2))


if __name__=='__main__':
    build(Path(sys.argv[1]))
