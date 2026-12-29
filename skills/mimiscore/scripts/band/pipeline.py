"""Receipted, append-only exports. In-progress stages never enter a release."""
from pathlib import Path
import os,subprocess,sys,uuid,time,platform,collections
from .model import dump,read,sha,hashobj,require,validate,Clock
HERE=Path(__file__).resolve().parent
SKILL=HERE.parents[1]
VERSION='1.1.0'
STEPS={'export':['01_master','02_audio','03_gp','04_print'],'layout':['01_master','04_print'],
       'preview':['01_master','02_audio'],'gp':['01_master','03_gp']}
def fingerprint():
    dirs=[HERE.parent,SKILL/'environment']
    return {p.relative_to(SKILL).as_posix():sha(p) for d in dirs for p in sorted(d.rglob('*'))
            if p.is_file() and p.suffix in {'.py','.cjs','.ps1','.json'}} | {name:sha(SKILL/name) for name in ('mimiscore.ps1','bt.ps1')}
def inventory(p):
    d={}
    for f in sorted(p.rglob('*')):
        require(not f.is_symlink() and not (getattr(f.lstat(),'st_file_attributes',0)&1024),'不支持链接 '+f.name)
        if f.is_file():d[f.relative_to(p).as_posix()]=sha(f)
    return d
def check_files(path,expected):
    found=inventory(path)
    bad=sorted(k for k in expected.keys() | found.keys() if expected.get(k)!=found.get(k))
    require(not bad,'缺件或检测到外部修改，保留现场，另开版本 '+str(bad[:10]))

def required_files(step, doc):
    """Check deliverables independently of the inventory made by the producer."""
    parts = {track['id'] for track in doc['tracks']}
    if step == '01_master':
        return {'master.json','actions.json','clock.json','manual.json','review.json'}
    if step == '02_audio':
        return {'render.json','band.mid','wav/mix.wav'} | {f'wav/{k}.wav' for k in parts}
    if step == '03_gp':
        return {'band.gp','report.json'}
    require(step == '04_print', '未知导出阶段')
    return ({'pages.json','01_总谱/full.pdf','MusicXML/full.musicxml'}
            | {f'02_分谱/{k}.pdf' for k in parts}
            | {f'MusicXML/{k}.musicxml' for k in parts})

def check_required(folder, step, doc, files):
    names = required_files(step, doc)
    missing = sorted(k for k in names if k not in files or not (folder/k).stat().st_size)
    require(not missing, f'{step} 缺少必交文件或内容为空 {missing[:10]}')

def check_step(dest,plan,step):
    p=dest/step
    require(not p.is_symlink() and not (getattr(p.lstat(),'st_file_attributes',0)&1024),'不支持阶段链接 '+step)
    ticket=read(p/'receipt.json')
    require(ticket['stage']==step and ticket['plan']==hashobj(plan),'阶段来源不符 '+step)
    check_files(p,ticket['files']|{'receipt.json':sha(p/'receipt.json')})
    if plan['version']==VERSION:
        check_required(p,step,read(dest/'01_master/master.json'),ticket['files'])
    if step=='01_master':
        require(hashobj(read(p/'master.json'))==plan['input'],'封存母稿与本次输入不符')
    return ticket
def status(dest,strict=False):
    plan=read(dest/'plan.json')
    needed=STEPS[plan['mode']]
    finished=[]
    for s in needed:
        if (dest/s).exists():
            require(s==needed[len(finished)],'导出阶段缺失或顺序中断，请保留原件另开目录')
            check_step(dest,plan,s)
            finished.append(s)
    seal=dest/'complete.json'
    if seal.exists():
        data=read(seal)
        require(needed==finished and data['plan']==hashobj(plan),'封存不完整')
        check_files(dest,data['files']|{'complete.json':sha(seal)})
    require(not strict or seal.exists(),'尚未封存，请用原命令加 --resume')
    gp=read(dest/'03_gp/report.json') if '03_gp' in finished else {}
    return dict(complete=seal.exists(),mode=plan['mode'],finished=finished,missing=[s for s in needed if s not in finished],
        gpReviewRequired=gp.get('reviewRequired'),gpReviewIssues=gp.get('reviewIssues',[]),
        input=plan['input'],music='待听校与用户确认',version=plan['version'],
        scope='阶段清单和文件指纹。格式回读在生成时执行，旧封存不会自动获得新版回读。')
def exclusive(path,data):
    tmp=path.with_name('.'+uuid.uuid4().hex+'.tmp')
    dump(tmp,data);require(not path.exists(),'目标已存在');tmp.rename(path)
def run_step(step,d,p,doc,plan):
    if step=='01_master':
        dump(p/'master.json',doc)
        rep=validate(doc); c=Clock(doc)
        dump(p/'clock.json',[dict(index=i+1,startTick=c.t[i],seconds=c.s[i],**b) for i,b in enumerate(c.b)])
        dump(p/'actions.json',[dict(id=e['id'],layer=e['source'],part=e['track'],position=c.pos(e['t']),
                start=c.sec(e['t']),end=c.sec(e['t']+e['d']))for e in doc['events']])
        from .review import issues
        rep['playability']=issues(doc)
        from .actions import guitar_actions,prompts
        dump(p/'manual.json',guitar_actions(doc))
        rep['listeningPrompts']=prompts(doc)
        dump(p/'review.json',rep)
    elif step=='02_audio':
        from .render import render,midi
        take=doc
        if plan['mute']:
            take=dict(doc,events=[e for e in doc['events'] if e['source']!=plan['mute']])
            require(0<len(take['events'])<len(doc['events']),'静音层不存在或已无可发声动作')
        playback=render(take,p/'wav',plan['plain'])
        audio_files=inventory(p/'wav')
        midi_report=midi(take,p/'band.mid')
        check_files(p/'wav',audio_files)
        dump(p/'render.json',dict(audio=playback,midi=midi_report))
    elif step=='03_gp':
        subprocess.run([os.environ['BT_NODE'],HERE/'gp.cjs',d/'01_master/master.json',p/'band.gp',p/'report.json'],check=True)
        require(read(p/'report.json')['ok'],'GP 未通过结构回读')
    elif step=='04_print':
        from .notation import produce
        dump(p/'pages.json',produce(doc,p))
def export(doc,d,mode,resume=False,until=None,plain=False,mute=None):
    validate(doc)
    require(mode=='preview' or not (plain or mute),'仅 preview 支持 --plain 和 --mute')
    steps=STEPS[mode]; require(not until or until in steps,'错误的暂停阶段')
    plan=dict(input=hashobj(doc),schema=doc['schema'],mode=mode,version=VERSION,tools=fingerprint(),
        plain=plain,mute=mute,python=platform.python_version())
    if resume:
        require(read(d/'plan.json')==plan,'输入、参数或代码已变。请保留原目录，改用新版本重新导出。')
        prior=status(d)
        if prior['complete']:return prior
        require({p.name for p in d.iterdir()}==set(prior['finished'])|{'plan.json'},
                '发现未知文件，保留现场，另开版本')
    else:
        d.mkdir(parents=True,exist_ok=False);exclusive(d/'plan.json',plan)
    for step in steps:
        if (d/step).exists():check_step(d,plan,step)
        else:
            started=time.monotonic()
            # Separate sibling for failures. Original recordings and manual edits are never removed.
            p=d.parent/('.bt-work-'+uuid.uuid4().hex[:12]);p.mkdir()
            print('生成',step,p.name,flush=True)
            run_step(step,d,p,doc,plan)
            files=inventory(p)
            check_required(p,step,doc,files)
            dump(p/'receipt.json',dict(stage=step,plan=hashobj(plan),files=files,seconds=round(time.monotonic()-started,3)))
            require(not (d/step).exists(),'其他任务已写入该版本');p.rename(d/step)
        if step==until:return status(d)
    for s in steps:check_step(d,plan,s)
    require({p.name for p in d.iterdir()}==set(steps)|{'plan.json'},'发现未知文件，保留现场，另开版本')
    exclusive(d/'complete.json',dict(plan=hashobj(plan),files=inventory(d),technicalOnly=True,
        nativeGP='untested',listening='pending',players='pending',approval='pending'))
    return status(d,True)
