"""BandTranscriber CLI. Relative data paths are rooted at the selected workspace."""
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
    return p
def newjson(p,data):
    dump(target(p),data)
    return dict(file=p,hash=hashobj(data))
def parser():
    top=argparse.ArgumentParser(prog='bt.ps1 WORKSPACE',description='BandTranscriber '+VERSION)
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
    return top
def main(a):
    cmd=a.cmd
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
            report={k:data[k] for k in ('ok','error','totals','gpif','input','gp','limits','status','warnings') if k in data}
            if data.get('gpif',{}).get('warnings'):
                report.update(ok=False,reviewRequired=True,error='播放元数据变化，需在 GP8 人工核实，不能签为通过')
            return report
    if cmd=='players':
        from band.bundle import players
        return players(path(a.input),target(a.output))
    if cmd in ('status','verify'):return status(path(a.input),cmd=='verify')
    if cmd=='audit':
        from band.review import issues
        o=read(path(a.input));return validate(o)|dict(playability=issues(o))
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
        packet=path(a.packet);m=read(packet/'reveal.json');text=path(a.answer).read_text(encoding='utf-8-sig')
        require(text.strip(),'须保存原始回答或缺失原因')
        return newjson(a.output,dict(mapping=m,packet=sha(packet/'reveal.json'),answer=text,
                       mode='unavailable' if a.missing else 'reported',spatial=False,decision='pending'))
    if cmd=='bind':
        r=read(path(a.review));h=sha(path(a.take))
        require(r['mode']=='reported','缺失听觉，不能沿用听审')
        match=[m for m in r['mapping'][1:] if m['sha256']==h]
        require(match,'文件已变或非本轮候选，请重新听审')
        return dict(scope=match,acceptance='仍需核对实听范围、证据和取舍')
if __name__=='__main__':
    try:
        result=main(parser().parse_args());print(json.dumps(result,ensure_ascii=False,indent=1))
        if result.get('ok') is False:sys.exit(3)
    except Exception as exc:
        print(type(exc).__name__,str(exc),file=sys.stderr);sys.exit(2)
