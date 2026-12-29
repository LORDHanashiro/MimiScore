"""Shortlist phrases for review without auto-accepting or rewriting any event."""
from collections import defaultdict
from .model import sha,read,dump,require,hashobj,number
from .pipeline import status
from .analysis import blind
import soundfile as sf

def shortlist(items,limit,duration):
    # Keep roles distinct. A chord's ten simultaneous notes cannot outvote a phrase.
    groups=defaultdict(list)
    for i,q in enumerate(items):
        t=q['seconds']
        require(number(t) and 0<=t<=duration+.002,'分歧位置超出音频，请检查证据版本')
        if q['reason']=='release':
            a,b=q['observation'],q['target']
            t=max(t,min(a['end'],b['end'],duration))
        groups[q['role'],q['reason']].append((t,i))
    spans=[]
    for (role,kind),points in groups.items():
        # Recurrent octaves, extra attacks within a sustain and simultaneous
        # drum substitutions are listening prompts, not diagnoses.
        window=[]
        for t,i in sorted(points):
            if not window or t-window[-1][0]>1.15 or t-window[0][0]>4:
                window=[]
                spans.append((role,kind,window))
            window.append((t,i))
    def order(r):
        role,kind,windows=r
        sites=len(set(t for t,_ in windows))
        cue=0 if kind=='octave' and sites>=2 else 1 if kind.endswith('sustain') or kind=='drum-identity' else 2
        return cue,-min(sites,6),windows[0][0]
    result=[]
    queues=defaultdict(list)
    for r in sorted(spans,key=order):queues[r[0]].append(r)
    # Round-robin. Disagreements on a missing lane get one review opportunity too.
    while queues and len(result)<limit:
        for role in sorted(queues,key=lambda k:order(queues[k][0])):
            _,kind,pts=queues[role].pop(0)
            if not queues[role]:del queues[role]
            a,b=pts[0][0],pts[-1][0]
            if any(v['start']<=a and b<=v['end'] for v in result):continue
            result.append(dict(role=role,reason=kind,items=[i for _,i in pts],first=a,last=b,
                               start=max(0,a-1.6),end=min(duration,b+1.8)))
            if len(result)==limit:break
    return result

def make_queue(audio,report,out,take=None,limit=8):
    require(1<=limit<=24 and not out.exists(),'请选择新目录，选段数为 1 到 24')
    d=read(report)
    require(d.get('schema')=='bt-disputes/1' and d['audio']==sha(audio),'录音与分歧报告不一致')
    files=[audio]
    if take:
        verified=status(take,True)
        require(verified['input']==d['target'] and verified['mode'] in ('export','preview'),
                '必须使用本次母稿完整封存的试听或导出')
        plan=read(take/'plan.json')
        require(not plan.get('mute'),'请提供未静音的合奏')
        files.append(take/'02_audio/wav/mix.wav')
    span=sf.info(audio).duration
    chosen=shortlist(d['items'],limit,span)
    require(chosen,'没有可切出的分歧，先检查覆盖范围')
    out.mkdir(parents=True)
    for i,r in enumerate(chosen,1):
        loc=out/f'{i:02}'
        if take:
            # Do not silently shorten a reference if the render ends before a cue.
            if sf.info(files[1]).duration<=r['last']:
                r['takeMissing']=True
        if not take or r.get('takeMissing'):
            from .analysis import waves,RATE
            loc.mkdir()
            y=waves(audio,r['start'],r['end']-r['start'])
            sf.write(loc/'reference.wav',y,RATE,subtype='FLOAT')
            r['mode']='reference-only'
        else:
            info=blind(files,loc,r['start'],r['end']-r['start'],None)
            r['mode']='reference-and-take'
            r['actualSeconds']=info['seconds']
        r.update(folder=loc.name,decision='pending')
    require(d['audio']==sha(audio),'切片期间音频改变，保留现场，重做')
    dump(out/'queue.json',dict(schema='bt-listen/1',report=hashobj(d),recording=d['audio'],windows=chosen,
        totalQuestions=len(d['items']),verifiedByEar=False,scope='优先复听样本。不能推定未听段落无误。'))
    return dict(windows=len(chosen),totalQuestions=len(d['items']),verifiedByEar=False)
