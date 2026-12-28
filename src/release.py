"""Build all local distributions from an explicit list of redistributable text."""
from pathlib import Path
import hashlib,json,re,sys,zipfile,os
BASE=Path(__file__).resolve().parent
PREFIX='skills/band-transcription/'
def check(test,msg):
    if not test:raise ValueError(msg)
def digest(b):return hashlib.sha256(b).hexdigest()
def encoded(obj):
    return (json.dumps(obj,ensure_ascii=False,indent=2)+'\n').encode('utf8')
def scan(name,b):
    t=b.decode('utf-8-sig')
    check('\0' not in t and len(b)<250000,'opaque file '+name)
    patterns=[r'(?i)\b[a-z]:[\\/]',r'(?i)(?:/Us'+r'ers/|/ho'+r'me/|(?<![\w\\])\\\\[A-Za-z0-9_-]{2,}\\[A-Za-z0-9_-]+\\)',r'(?i)\b(?:sk|ghp|xoxb)[-_][A-Za-z0-9_-]{12,}',
       r'(?i)(?:password|api[_-]?key|authorization|token)\s*[:=]\s*["\x27]?[^\s"\x27]{6,}',
       r'(?i)BEGIN [\w ]*PRIVATE KEY',r'(?i)[?&](?:signature|access_token|auth|token|key)=',r'\b(?:01[_]Inbox|02[_]Projects|05[_]Work|03[_]Runs)\b']
    for p in patterns:check(not re.search(p,t),'release blocked: private material in '+name)
def load(base=BASE):
    runtime='SKILL.md bt.ps1 agents/openai.yaml environment/prepare.py environment/README.md environment/setup.ps1 environment/windows-x64.lock.json scripts/bt.py'.split()
    runtime+=['references/'+s+'.md' for s in 'commands hearing inputs layout print research score session'.split()]
    runtime.append('references/references.tsv')
    runtime+=['scripts/band/'+s for s in 'fetch.py intake.cjs intake.py relisten.py stems.py playback_check.py'.split()]
    runtime+=['scripts/band/'+s for s in 'analysis.py bundle.py fixtures.py gp-container.cjs gp-plan.cjs gp.cjs model.py notation_xml.py notation.py pipeline.py render.py review.py'.split()]
    user=['README.md','TRIAL.md','NOTICES.md','plugin.json']+[PREFIX+p for p in runtime]
    developer=['release.py','MAINTAIN.md','.gitignore','tests/test_release.py','tests/test_review.py','tests/test_gp.py','tests/test_audio.py']
    developer+=['tests/test_'+s+'.py' for s in 'fetch gp4 intake print4 sound4 stems gp5 sound5 xml5 pdf5'.split()]
    allowed=set(user+developer)
    for f in base.rglob('*'):
        name=f.relative_to(base).as_posix()
        if name.split('/')[0]=='.git':continue
        check(not f.is_symlink() and not (getattr(f.lstat(),'st_file_attributes',0)&1024),'link '+name)
        if f.is_file():check(name in allowed,'unlisted file, exclude or audit first: '+name)
    files={n:(base/n).read_bytes() for n in sorted(allowed)}
    for name,b in files.items():scan(name,b)
    info=json.loads(files['plugin.json'])
    version=info['version']
    check(re.fullmatch(r'\d+\.\d+\.\d+-rc\.\d+',version),'expected candidate version')
    check(("VERSION='"+version+"'").encode() in files[PREFIX+'scripts/band/pipeline.py'],'version mismatch')
    check(version.encode() in files['README.md'],'update release notes first')
    for name,b in files.items():
        if not name.endswith('.md'):continue
        for link in re.findall(r'\]\(([^)]+)\)',b.decode()):
            if link.startswith(('https://','#')):continue
            check((Path(name).parent/link.split('#')[0]).as_posix() in allowed,'broken link: '+link)
    return files,{n:files[n] for n in user},info
def write(path,files,folder):
    listing={folder+'/'+name:b for name,b in sorted(files.items())}
    with zipfile.ZipFile(path,'x') as z:
        for n,b in listing.items():
            entry=zipfile.ZipInfo(n,(2026,1,1,0,0,0));entry.create_system=3;entry.external_attr=0o100644<<16
            z.writestr(entry,b,compress_type=zipfile.ZIP_STORED)
    with zipfile.ZipFile(path) as z:
        check(z.namelist()==list(listing) and all(z.read(n)==b for n,b in listing.items()),'archive mismatch')
    return {'sha256':digest(path.read_bytes()),'bytes':path.stat().st_size,'files':len(files)}
def build(out):
    files,user,info=load();v=info['version'];name=info['name']
    market={'name':'band-local','interface':{'displayName':'BandTranscriber Local'},
        'plugins':[{'name':name,'source':{'source':'local','path':'./plugins/'+name},
        'policy':{'installation':'AVAILABLE','authentication':'ON_INSTALL'},'category':'Productivity'}]}
    plugin={'plugins/'+name+'/'+k:b for k,b in user.items()}
    plugin.update({'.agents/plugins/marketplace.json':encoded(market),'plugins/'+name+'/.codex-plugin/plugin.json':user['plugin.json'],
                   'README.md':user['README.md'],'TRIAL.md':user['TRIAL.md']})
    plugin['NOTICES.md']=user['NOTICES.md']
    out=out.resolve();check(not out.is_relative_to(BASE),'build outside source')
    out.mkdir(parents=True,exist_ok=False)
    report={'version':v,'status':'candidate','shared':{k:digest(b) for k,b in user.items()},'archives':{}}
    for label,content in [('Windows',user),('Plugin',plugin),('Source',files)]:
        stem='BandTranscriber-'+label+'-'+v
        report['archives'][stem+'.zip']=write(out/(stem+'.zip'),content,stem)
    (out/'inventory.json').write_bytes(encoded(report))
    (out/'SHA256SUMS.txt').write_bytes(''.join(x['sha256']+'  '+k+'\n' for k,x in report['archives'].items()).encode())
    print(json.dumps(report['archives'],indent=2))
if __name__=='__main__':build(Path(sys.argv[1]))
