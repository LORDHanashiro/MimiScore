# MimiScore | Free for personal, non-commercial use only. See LICENSE.
# MimiScore | 仅限个人非商业用途免费使用。详见 LICENSE。
"""MimiScore CLI. Relative data paths are rooted at the selected workspace."""
import argparse,os,sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from band.model import dump,read,validate,sha,require,convert,hashobj
from band.pipeline import status,export,VERSION,STEPS
from band.fixtures import sample
ROOT=Path(os.environ['BT_WORK']).resolve()

def path(s):
    return (ROOT/Path(s)).resolve()
def target(s):
    p=path(s)
    require(p!=ROOT and p.is_relative_to(ROOT) and not p.is_relative_to(ROOT/'.bt'),'输出须在工作区内，且不能写入环境目录')
    for parent in p.parents:
        if parent==ROOT:break
        if (parent/'plan.json').is_file() and (parent/'complete.json').is_file():
            raise ValueError('输出不能放在已封存目录内部，请在外层创建新路径')
    return p
def newjson(p,data):
    dump(target(p),data)
    return dict(file=p,hash=hashobj(data))
def parser():
    top=argparse.ArgumentParser(prog='mimiscore.ps1 WORKSPACE',description='MimiScore '+VERSION)
    sub=top.add_subparsers(dest='cmd',required=True)
    def cmd(name,*fields):
        p=sub.add_parser(name)
        for k in fields:p.add_argument(k)
        return p
    for k in [*STEPS,'demo']:
        p=cmd(k,'input','output')
        p.add_argument('--resume',action='store_true')
        p.add_argument('--until',choices=STEPS['export'])
        if k=='preview':
            p.add_argument('--plain',action='store_true')
            p.add_argument('--mute',metavar='SOURCE')
    for k in ['verify','status','audit']:cmd(k,'input')
    cmd('compare','reference','input')
    cmd('followup','recording','input','log','output').add_argument('--before')
    p=cmd('team','recording','input','plan','output')
    for field in ('previous','log','before','listener','answer','take'):p.add_argument('--'+field)
    p=cmd('relisten','reference','input','output')
    p.add_argument('--part')
    p.add_argument('--bars',nargs=2,type=int,metavar=('FIRST','LAST'))
    p.add_argument('--action')
    p=cmd('inspect-score','input','output')
    p.add_argument('--offset',type=float,default=0.)
    p=cmd('fetch','url','output')
    p.add_argument('--tool',required=True)
    p=cmd('stems','input','output')
    p.add_argument('--python',required=True)
    p.add_argument('--weights',required=True)
    p.add_argument('--device',choices=('cpu','cuda'),default='cpu')
    cmd('observe','recording','folder','output')
    p=cmd('bandscribe','recording','output')
    p.add_argument('--runtime')
    p.add_argument('--models')
    p.add_argument('--resume',action='store_true')
    p.add_argument('--drums-only',action='store_true')
    p.add_argument('--drum-grid',choices=['auto','1/8','1/16','1/32'],default='auto')
    p=cmd('listen-queue','recording','report','output')
    p.add_argument('--take')
    p.add_argument('--limit',type=int,default=8)
    p=cmd('disputes','recording','evidence','output')
    p.add_argument('--master')
    p.add_argument('--layer',default='written')
    p.add_argument('--role',choices=['voice','guitar','bass','keys','drums','other'])
    p.add_argument('--region',nargs=2,type=float)
    p.add_argument('--ms',type=float,default=50.)
    p.add_argument('--rhythm-tool')
    cmd('players','input','output')
    cmd('check-gp','input','gp')
    cmd('sample','sample','output')
    cmd('convert','input','meta','output')
    cmd('analyze','input','version','output')
    p=cmd('grid','title','output')
    p.add_argument('--meter',default='4/4')
    for f,kind,default in [('offset',float,0),('bpm',float,120),('bars',int,4),('pickup',int,0),('key',int,0)]:
        p.add_argument('--'+f,type=kind,default=default)
    p=cmd('suggest','analysis','grid','output')
    p.add_argument('--step',type=int,default=240)
    p=cmd('blind','output','reference');p.add_argument('takes',nargs='+')
    p.add_argument('--start',type=float,default=0)
    p.add_argument('--seconds',type=float,default=16)
    p.add_argument('--seed',type=int)
    p=cmd('heard','packet','answer','output')
    p.add_argument('--missing',action='store_true')
    cmd('bind','review','take')
    p=cmd('crew-init','recording','output','run')
    p.add_argument('parts',nargs='+',metavar='part=role')
    for name in ('crew-brief','crew-lock'):cmd(name,'recording','plan','output')
    cmd('crew-parts','input','plan','output')
    batch=('recording','input','plan','lock','manifest','ledger')
    cmd('crew-stage',*batch,'output')
    p=cmd('crew-check',*batch,'reviews','output')
    for field in ('previous','log','before','answer','take'):p.add_argument('--'+field)
    cmd('exchange-send','spec','payload','output')
    cmd('exchange-check','manifest','output')
    cmd('layers','recording','input','ledger','output')
    cmd('panel-q','packet','output','listener')
    cmd('panel-r','packet','question','first','output','listener')
    cmd('panel-result','packet','question','first','comparison','answer','identity','output')
    return top

def collaboration(a):
    from band import crew,exchange,layers,panel
    cmd=a.cmd
    def load(name):return read(path(getattr(a,name)))
    out=target(a.output)
    if cmd=='exchange-send':
        record=exchange.submit(ROOT,load('spec'),Path(a.payload),Path(a.output))
        return {k:record[k] for k in ('task','author','rev','recordHash','payloadHash')}
    if cmd.startswith('panel-'):
        packet=path(a.packet)
        if cmd=='panel-q':return panel.open_question(packet,out,a.listener)
        q=target(a.question)
        if cmd=='panel-r':return panel.open_comparison(packet,q,path(a.first),out,a.listener)
        r=target(a.comparison)
        require(not any(out.is_relative_to(p) for p in (packet,q,r)),'原答须存放在题包和发题目录之外')
        data=panel.finish(packet,q,path(a.first),r,path(a.answer),load('identity'))
        return newjson(a.output,data)|{k:data['panel'][k] for k in ('independent','reasons')}
    if cmd=='crew-init':return newjson(a.output,crew.draft(path(a.recording),a.run,a.parts))
    if cmd=='crew-brief':return crew.brief(path(a.recording),load('plan'),out)
    if cmd=='crew-lock':return newjson(a.output,crew.freeze(path(a.recording),load('plan')))
    if cmd=='crew-parts':return crew.parts(load('input'),load('plan'),out,root=ROOT)
    if cmd=='layers':
        report=layers.inspect_layers(path(a.recording),load('input'),load('ledger'))
    else:
        manifest=load('manifest')
        out=exchange.ensure_report_path(ROOT,manifest,Path(a.output))
        if cmd=='exchange-check':
            report=exchange.review(ROOT,manifest)
        else:
            args=ROOT,path(a.recording),load('input'),load('plan'),load('lock'),manifest,load('ledger')
            if cmd=='crew-stage':return crew.stage(*args,out)
            opts={k:load(k) for k in ('previous','log','before','answer') if getattr(a,k)}
            report=crew.audit(*args,path(a.reviews),take=path(a.take) if a.take else None,**opts)
    dump(out,report)
    return dict(file=a.output,hash=hashobj(report),**{k:report[k] for k in (
        'ok','decision','blockers','issues','errors','unresolved') if k in report})

def main(a):
    cmd=a.cmd
    if cmd.startswith(('crew-','panel-','exchange-')) or cmd=='layers':
        return collaboration(a)
    if cmd=='observe':
        from band.observer import observe
        return observe(path(a.recording),path(a.folder),target(a.output))
    if cmd=='bandscribe':
        from band.bandscribe import run
        return run(path(a.recording),target(a.output),path(a.runtime) if a.runtime else None,
                   path(a.models) if a.models else None,a.drum_grid,a.drums_only,a.resume)
    if cmd=='listen-queue':
        from band.listen_queue import make_queue
        return make_queue(path(a.recording),path(a.report),target(a.output),path(a.take) if a.take else None,a.limit)
    if cmd=='disputes':
        from band.disputes import compare_notes
        return compare_notes(path(a.recording),path(a.evidence),target(a.output),
                       path(a.master) if a.master else None,a.layer,a.role,a.region,a.ms,
                       path(a.rhythm_tool) if a.rhythm_tool else None)
    if cmd=='inspect-score':
        from band.intake import inspect_score
        return newjson(a.output,inspect_score(ROOT/Path(a.input),offset_seconds=a.offset))
    if cmd=='fetch':
        from band.fetch import fetch
        return fetch(a.url,target(a.output),Path(a.tool))
    if cmd=='stems':
        from band.stems import separate
        return separate(path(a.input),target(a.output),Path(a.python),ROOT/Path(a.weights),a.device)
    if cmd=='relisten':
        from band.relisten import changes
        data=changes(read(path(a.reference)),read(path(a.input)),a.part,a.bars,a.action)
        return newjson(a.output,data)|dict(ranges=len(data['windows']),items=len(data['changes']))
    if cmd=='check-gp':
        import subprocess,tempfile
        source=path(a.input);gp=path(a.gp)
        validate(read(source))
        with tempfile.TemporaryDirectory(dir=ROOT/'.bt/tmp') as work:
            report=Path(work)/'audit.json'
            proc=subprocess.run([os.environ['BT_NODE'],Path(__file__).parent/'band/gp.cjs',source,gp,report,'--verify'],
                                stdout=subprocess.PIPE,timeout=120)
            if not report.is_file():raise ValueError('GP 读回失败，检查路径和版本')
            data=read(report)
            report={k:data[k] for k in ('ok','error','totals','gpif','input','gp','limits','status','warnings','reviewRequired','reviewIssues') if k in data}
            from collections import Counter
            differences=data.get('playbackReview',[])
            report['playbackCounts']=dict(Counter(v['reason'] for v in differences))
            report['playbackExamples']=differences[:5]
            if data.get('gpif',{}).get('warnings') or data.get('reviewRequired'):
                report.update(ok=False,reviewRequired=True)
                report.setdefault('error','播放设置或奏法需在 GP8 人工核实，不能签为通过')
            return report
    if cmd=='players':
        from band.bundle import players
        return players(path(a.input),target(a.output))
    if cmd in ('status','verify'):return status(path(a.input),cmd=='verify')
    if cmd=='audit':
        from band.review import issues
        from band.actions import prompts
        o=read(path(a.input));return validate(o)|dict(playability=issues(o),listeningPrompts=prompts(o))
    if cmd=='followup':
        from band.actions import followup
        report=followup(path(a.recording),read(path(a.input)),read(path(a.log)),read(path(a.before)) if a.before else None)
        return newjson(a.output,report)|dict(unresolved=report['unresolved'])
    if cmd=='team':
        from band.team import handoff
        opts={k:read(path(getattr(a,k))) for k in ('previous','log','before','answer') if getattr(a,k)}
        doc=read(path(a.input));audio=None
        if a.take:
            folder=path(a.take)
            checked=status(folder,True)
            require(checked['mode'] in ('export','preview') and checked['input']==hashobj(doc),
                    '请提供本母稿的完整试听或导出目录')
            plan=read(folder/'plan.json')
            require(not plan.get('mute') and not plan.get('plain'),'请使用常规全轨合奏核对')
            audio=folder/'02_audio/wav/mix.wav'
        report=handoff(path(a.recording),doc,read(path(a.plan)),listener=a.listener,take=audio,**opts)
        if audio:report['blind']['planHash']=hashobj(plan)
        return newjson(a.output,report)|{k:report[k] for k in ('warnings','unresolved','unmapped','missingChecks')}
    if cmd=='compare':
        from band.review import compare
        return compare(read(path(a.reference)),read(path(a.input)))
    if cmd=='sample':return newjson(a.output,sample(a.sample))
    if cmd=='convert':
        src=read(path(a.input));meta=read(path(a.meta))
        doc,loss=convert(src,meta);report=validate(doc)
        out=target(a.output);out.mkdir(exist_ok=False,parents=True)
        dump(out/'master.json',doc);dump(out/'migration.json',loss);dump(out/'audit.json',report)
        return dict(events=report['events'],candidate=len(report['pending']))
    if cmd in STEPS or cmd=='demo':
        doc=sample(a.input) if cmd=='demo' else read(path(a.input))
        return export(doc,target(a.output),'export' if cmd=='demo' else cmd,
                   a.resume,a.until,getattr(a,'plain',False),getattr(a,'mute',None))
    if cmd=='analyze':
        from band.analysis import inspect_audio
        require('://' not in a.input,'请先核实链接、授权与录音版本。无法取得时保留受阻状态，提供本地音频再继续。')
        require(a.version.strip(),'请写明录音版本')
        src=path(a.input);out=target(a.output);before=sha(src)
        report=inspect_audio(src,out)
        require(sha(src)==before,'原录在分析期间改变，请重新入库')
        dump(out/'source.json',dict(version=a.version,file=src.name,sha256=before,decodedRate=44100,
             analysisRate=16000,stereoEvidence='check original channels before assigning sides'))
        return report
    if cmd=='grid':
        num,den=map(int,a.meter.split('/'))
        require(0<num<=64 and den in (1,2,4,8,16,32) and 0<a.bars<15001 and 10<=a.bpm<=600 and
                0<=a.pickup<=3840*num//den and 0<=a.offset<=3600 and abs(a.key)<=7,'检查时间轴输入')
        bars=[dict(num=num,den=den,bpm=a.bpm,ticks=3840*num//den) for _ in range(a.bars)]
        if a.pickup:bars[0]['ticks']=a.pickup
        return newjson(a.output,dict(schema='bt/1',title=a.title,artist='',edition='draft',transcriber='',ppq=960,
          key=a.key,offset=a.offset,bars=bars,tracks=[dict(id='guide',name='参考线',kind='voice',program=53)],events=[]))
    if cmd=='suggest':
        from band.analysis import propose
        g=path(a.grid)
        return newjson(a.output,propose(path(a.analysis),g,read(g)['tracks'][0]['id'],a.step))
    if cmd=='blind':
        from band.analysis import blind
        return blind([path(p) for p in [a.reference,*a.takes]],target(a.output),a.start,a.seconds,a.seed)
    if cmd=='heard':
        from band.analysis import check_packet
        packet=path(a.packet);m=check_packet(packet);text=path(a.answer).read_text(encoding='utf-8-sig')
        require(text.strip(),'须保存原始回答或缺失原因')
        record=dict(mapping=m,packet=sha(packet/'reveal.json'),answer=text,
                    mode='unavailable' if a.missing else 'reported',spatial=False,decision='pending')
        return newjson(a.output,dict(record,recordHash=hashobj(record)))
    if cmd=='bind':
        r=read(path(a.review));h=sha(path(a.take))
        fingerprint=r.pop('recordHash',None)
        require(fingerprint==hashobj(r),'旧版答卷或内容有变，请在新目录重新听审')
        require(r['mode']=='reported','缺失听觉，不能沿用听审')
        match=[m for m in r['mapping'][1:] if m['sha256']==h]
        require(match,'文件已变或非本轮候选，请重新听审')
        return dict(scope=match,identicalTakes=len(match)>1,acceptance='仅核候选内容。仍需核对实听范围、证据和取舍，内容相同的候选不能投票区分。')
if __name__=='__main__':
    try:
        result=main(parser().parse_args());print(json.dumps(result,ensure_ascii=False,indent=1))
        if result.get('ok') is False:sys.exit(3)
    except Exception as exc:
        print(type(exc).__name__,str(exc),file=sys.stderr);sys.exit(2)
