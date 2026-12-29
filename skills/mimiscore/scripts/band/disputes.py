"""Pair observations on the recording clock. Generate listening questions, never edit the score."""
from collections import defaultdict,Counter
from bisect import bisect_left,bisect_right
from pathlib import Path
from .model import validate,read,require,number,Clock,release_tick,sha,dump,hashobj,pending_action
from .observer import note,FAMILIES,LIMIT,duration_of
import math,hashlib,sys,subprocess,tempfile,json

def from_master(m):
    validate(m)
    c=Clock(m)
    roles={t['id']:t['kind'] for t in m['tracks']}
    rows=[]
    for e in m['events']:
        k=e['track']
        # A sung pitch target does not add an attack. A keyboard sweep does.
        for j,(at,n,d,v) in enumerate(e.get('sweep') or [[0,e['n'],release_tick(e,roles[k])-e['t'],e['v']]]):
            t=e['t']+at
            rows.append(note(e['id'],roles[k],n,c.sec(t),c.sec(t+d),track=k,sub=j,
                    bar=c.idx(t)+1,layer=e['source'],targets=len(e.get('targets',[])),pending=pending_action(e)))
    return rows

def assign(left,right,tol,substitution=False):
    """Maximum number then minimum total onset error. One private unmatched column per row."""
    if not left or not right:return []
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import min_weight_full_bipartite_matching
    t=[r['on'] for r in right]
    rows=[];cols=[];weights=[]
    # Dummy penalty exceeds the cost of all possible real edges in an assignment.
    penalty=(len(left)+1)*(tol+2.)
    for i,e in enumerate(left):
        a=bisect_left(t,e['on']-tol-1e-9); b=bisect_right(t,e['on']+tol+1e-9)
        require(len(rows)+b-a<=2000000,'匹配范围过密，缩小时间段或指定声部')
        for j in range(a,b):
            bonus=0
            if substitution:
                if e['role']!='drums' and abs(e['pitch']-right[j]['pitch'])!=12:bonus=1e-5
            else:
                bonus=min(1.,abs(e['end']-right[j]['end']))*1e-6
            rows.append(i);cols.append(j);weights.append(1.+abs(e['on']-t[j])+bonus)
        rows.append(i);cols.append(len(t)+i);weights.append(penalty)
    graph=csr_matrix((weights,(rows,cols)),shape=(len(left),len(right)+len(left)))
    a,b=min_weight_full_bipartite_matching(graph)
    return [(left[i],right[j]) for i,j in zip(a,b) if j<len(t)]

def task(left,right,tol):
    # Isolate pitch classes first so a near wrong note can never consume a valid match.
    groups=defaultdict(lambda:[[],[]])
    for side,data in enumerate((left,right)):
        for r in data:groups[r['role'],r['pitch']][side].append(r)
    pairs=[pair for a,b in groups.values() for pair in assign(a,b,tol)]
    used={id(e) for pair in pairs for e in pair}
    detail=[]
    for a,b in pairs:
        if a['role']!='drums' and abs(a['end']-b['end'])>max(.05,.2*(a['end']-a['on']))+1e-9:
            detail.append(('release',a,b))
    # Treat substitutions as questions, never as matched notes.
    for role in sorted(set(r['role'] for r in left+right)):
        x=[e for e in left if e['role']==role and id(e) not in used]
        y=[e for e in right if e['role']==role and id(e) not in used]
        for a,b in assign(x,y,tol,True):
            used.update([id(a),id(b)])
            category='drum-identity' if role=='drums' else ('octave' if abs(a['pitch']-b['pitch'])==12 else 'pitch')
            detail.append((category,a,b))
    for side,data,opposite in [('observation-only',left,right),('target-only',right,left)]:
        onsets=defaultdict(list)
        spans=defaultdict(list)
        for a in opposite:
            key=a['role'],a['pitch']
            onsets[key].append(a['on'])
            span=spans[key]
            span.append(max(a['end'],span[-1] if span else 0))
        for r in data:
            if id(r) in used:continue
            key=r['role'],r['pitch']
            k=bisect_left(onsets[key],r['on'])-1
            reason=side
            if k>=0 and spans[key][k]>r['on']+1e-6 and r['role']!='drums':
                reason+=':retrigger-or-sustain'
            detail.append((reason,r,None) if data is left else (reason,None,r))
    return pairs,detail

def segment_audit(script,role,start,end,tol,left,right):
    # Pinned MIT upstream, supplied separately. Map 1 quarter to 1 second of the original time axis.
    require(role=='drums' and end-start<=60 and left and right,'外部节奏脚本只接受两侧有起音的 ≤60 秒鼓选段')
    expected='875c14730977a64af9cefe45792117bed2941e73154a905cbc0d370ad194a627'
    require(script.is_file() and script.stat().st_size<65536,'请提供已核验的节奏脚本')
    source=script.read_bytes()
    require(hashlib.sha256(source).hexdigest()==expected,'外部审计脚本版本或内容不符，拒绝执行')
    size=end-start
    marks=sorted(set(e['on']-start for e in left))
    actual=[[e['on']-start,e['pitch'],min(.001,(end-e['on'])/2)]for e in right]
    label='model observations on source clock, not ground truth'
    events=dict(time=[4,4],tempo=60,bars=[dict(length=size)],tracks=[dict(part='drums',bar=1,events=actual)])
    evidence=dict(version=1,tolerance_quarters=tol,phrases=[dict(id='selected',parts=['drums'],
                  start=[1,0],end=[1,size],onsets=marks,source=label)])
    with tempfile.TemporaryDirectory() as temp:
        p=Path(temp)
        (p/'rhythm.py').write_bytes(source)
        dump(p/'events.json',events);dump(p/'evidence.json',evidence)
        result=subprocess.run([sys.executable,'-I','-B','-X','utf8',p/'rhythm.py','--events','events.json',
                '--evidence','evidence.json','--report','result.json'],cwd=p,capture_output=True,timeout=30)
        require(result.returncode in (0,2) and (p/'result.json').is_file(),'节奏脚本无法核查，保留片段另验')
        r=read(p/'result.json')
    r.update(tool=expected,origin=start,missingSeconds=[round(start+v,6)for v in r['phrases'][0]['missing_onsets']],
             limitation='合并同拍。只核起音，不验鼓件和时值。没有单独核定速度锚点。')
    return r

def meter_review(ev,doc,start,end):
    """Compare the notation pulse, independently of note-on matching."""
    if not ev.get('clock'):return {'scope':'unavailable','conflicts':[]}
    c=Clock(doc)
    rows=ev['clock']
    conflicts=[]
    for i,b in enumerate(rows):
        lo,hi=b['start_time'],b['end_time']
        if hi<=max(start,c.s[0]) or lo>=min(end,c.s[-1]):continue
        j=min(len(c.b)-1,max(0,bisect_right(c.s,max(lo,start)+.001)-1))
        while j<len(c.b) and c.s[j]<min(end,hi):
            a=c.b[j]
            t=max(start,c.s[j],lo);z=min(end,c.s[j+1],hi)
            key=(f"{b['numerator']}/{b['denominator']}",f"{a['num']}/{a['den']}")
            if z-t>.02 and key[0]!=key[1]:
                if conflicts and conflicts[-1]['meters']==key and t<=conflicts[-1]['end']+.021:
                    conflicts[-1]['end']=z
                else:
                    conflicts.append(dict(meters=key,start=t,end=z,sourceBar=i+1,targetBar=j+1))
            j+=1
    return dict(scope='观察拍号与母稿拍号。分组不同须复听重拍，不据此判错或更改速度。',conflicts=conflicts)

def compare_notes(audio,source,out,master=None,layer='written',role=None,region=None,ms=50.,rhythm=None):
    require(number(ms) and 0<=ms<=250,'起音容差 0–250 毫秒')
    require(source.stat().st_size<=LIMIT,'证据过大，请拆分段落')
    ev=read(source)
    require(ev['schema']=='bt-evidence/1' and ev['audio']==sha(audio),'录音与观察不匹配')
    ev_duration=duration_of(audio,ev['duration'])
    start,end=region if region else (0,ev_duration)
    require(number(start) and number(end) and 0<=start<end<=ev['duration']+.001,'检查范围须在原录之内')
    require(layer in ev['layers'],'缺少指定候选层')
    def load(name):
        rows=ev['layers'][name]
        require(len(rows)<=200000,'单层事件过多')
        result=[note(e['id'],e['role'],e['pitch'],e['on'],e['end'],e.get('confidence'),
                     track=e.get('track'),bar=e.get('bar')) for e in rows]
        require(len(result)==len(set(r['id']for r in result)),'重复观察 ID')
        return result
    left=load(layer)
    if master:
        doc=read(master)
        right=from_master(doc)
    else:
        require(layer!='written','比较落谱层请提供 --master，核量化请用 --layer raw_adtof_drums 等观察层')
        right=load('written')
    # A single raw lane has no observations for other families. Never grade them as missing.
    single=set(e['role'] for e in left)
    if layer!='written' and not role:
        require(len(single)==1,'分析多声部或空候选层时请给 --role')
        role=next(iter(single))
    require(not role or not single or role in single or layer=='written','所选层没有这一类声部')
    requested=set(ev.get('requested',single))
    require(requested<=set(FAMILIES.values()) and single<=requested,'证据声部范围不一致')
    scope=({role} if role else requested) & requested
    def selected(rows):
        return sorted((r for r in rows if r['role'] in scope and start<=r['on']<end),
                      key=lambda r:(r['on'],r['pitch'],r['end'],r['id']))
    x,y=selected(left),selected(right)
    tol=ms/1000
    pairs,questions=task(x,y,tol)
    roles=sorted(set(e['role']for e in x+y))
    counts={k:dict(observed=sum(e['role']==k for e in x),target=sum(e['role']==k for e in y),
                   paired=sum(a['role']==k for a,b in pairs))for k in roles}
    extra=segment_audit(rhythm,role,start,end,tol,x,y) if rhythm else None
    items=[]
    for what,a,b in questions:
        r=a or b
        items.append(dict(reason=what,role=r['role'],seconds=round(r['on'],6),
                          observation=a,target=b))
    items.sort(key=lambda x:x['seconds'])
    windows=[]
    for i,it in enumerate(items):
        ts=it['seconds']
        if not windows or ts-windows[-1]['first']>=4 or ts-windows[-1]['last']>1:
            windows.append(dict(first=ts,last=ts,start=max(0,round(ts-1,5)),items=[]))
        w=windows[-1];w['last']=ts;w['end']=min(ev['duration'],round(ts+1.5,5));w['items'].append(i)
    missing=sorted(set(FAMILIES.values())-{r['role'] for r in x})
    outside=lambda rows:sum(r['role'] in scope and not 0<=r['on']<ev_duration for r in rows)
    crossing=[dict(side=name,id=r['id'],role=r['role'],start=r['on'],end=r['end'])
              for name,rows in [('observed',left),('target',right)] for r in rows
              if r['role'] in scope and r['on']<start<r['end']]
    meter=meter_review(ev,doc,start,end) if master else None
    outcome='needs-review' if items or crossing or outside(left) or outside(right) or (meter and meter['conflicts']) else ('no-observed-differences' if x and y else 'uncovered')
    report=dict(schema='bt-disputes/1',scope=[start,end],layer=layer,role=role,
        evidence=hashobj(ev),audio=ev['audio'],target=hashobj(doc) if master else 'written',onsetMs=ms,
        roles=counts,uncovered=missing,observationCount=len(x),targetCount=len(y),
        observedOutsideRecording=outside(left),targetOutsideRecording=outside(right),
        crossings=crossing,examined=sorted(scope),sourceWarnings=len(ev.get('warnings',[]))+ev.get('externalWarnings',0),
        paired=len(pairs),questions=len(items),byReason=dict(Counter(q['reason']for q in items)),
        upstreamRhythm=extra,listeningWindows=len(windows),status=outcome,
        musicalAccuracyVerified=False,scopeNote='按同类角色配对，不判断双吉他、唱词、鼓强弱、叠录或实际演奏。只比较段内起音，边界需扩窗。')
    report['meterConflicts']=len(meter['conflicts']) if meter else None
    dump(out,report|dict(windows=windows,items=items,meter=meter))
    return {k:v for k,v in report.items() if k not in ('upstreamRhythm','crossings')}|dict(crossingCount=len(crossing))
