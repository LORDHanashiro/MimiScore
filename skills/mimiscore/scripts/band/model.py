"""Versioned performance data, loss-aware adapters, reversible clock."""
from pathlib import Path
import bisect, hashlib, json, math, re, os, collections
from itertools import accumulate

def dump(path,obj):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf8') as fp:
        json.dump(obj,fp,ensure_ascii=False,allow_nan=False,indent=1)
        fp.write('\n')

def read(path):return json.loads(Path(path).read_bytes())
def sha(path):
    with open(path,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def hashobj(o):
    return hashlib.sha256(json.dumps(o,sort_keys=True,allow_nan=False,separators=(',',':')).encode()).hexdigest()

def require(test,error):
    if not test:raise ValueError(error)
def number(x):
    return type(x) in (int,float) and math.isfinite(x)

def gate_ticks(length, gate):
    """The score uses an integer tick gate, even across a tempo boundary."""
    return max(1,round(length*gate))

def playback_ticks(e,kind=None,plain=False):
    """Audition policy for one sounding note. Never edit written durations."""
    d=e['d']
    gate=e['gate']
    if e.get('staccato'):
        # Do not cut off a written action or halve an already short gate.
        if (kind!='drums' and not e.get('dead') and not e.get('sweep')
                and not e.get('bend') and len(e.get('targets',[]))<2):
            gate=min(gate,.5)
    elif plain and not e.get('bend'):
        gate=.94
        if e.get('targets'):
            gate=max(gate,(e['targets'][-1][0]+1)/d)
    return gate_ticks(d,gate)

def release_tick(e,kind=None):
    """The last key-up in a sweep may precede or outlive the written parent gate."""
    if e.get('sweep'):
        return e['t']+max(delta+duration for delta,_,duration,_ in e['sweep'])
    return e['t']+playback_ticks(e,kind)

def check_playback(e,kind,msg):
    sweep=e.get('sweep',[])
    require(isinstance(sweep,list),msg+' sweep 须为数组')
    if sweep:
        require(kind=='keys' and len(e.get('targets',[]))<=1,msg+' 只支持键盘单目标扫奏')
        prior=0
        for i,item in enumerate(sweep):
            require(isinstance(item,list) and len(item)==4 and all(type(q) is int for q in item),msg+' 扫奏子项需四个整数')
            at,pitch,dur,v=item
            require(prior<=at<at+dur<=e['d'] and 0<=pitch<=127 and 0<v<128,msg+' 扫奏时域、音高或力度错误')
            require(i>0 or (at==0 and pitch==e['n']),msg+' 扫奏必须从母音的起点和音高开始')
            prior=at
    if 'attack' in e:
        require(number(e['attack']) and e['attack']>=0,msg+' 起音时间须为非负秒数')
    if 'expression' in e:
        exp=e['expression']
        require(isinstance(exp,list) and exp and all(isinstance(p,list) and len(p)==2 and
                all(number(x) for x in p) and 0<=p[0]<=1 and 0<=p[1]<=127 for p in exp)
                and all(a[0]<=b[0] for a,b in zip(exp,exp[1:])) and any(p[1] for p in exp),
                msg+' expression 需递增位置和有效的 0 至 127 表情值')
def safeid(k):
    return isinstance(k,str) and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_-]{0,62}',k) and not re.fullmatch('(?i:con|nul|aux|prn|com[0-9]|lpt[0-9]|full|mix|score)',k)

class Clock:
    def __init__(self,o):
        self.b=o['bars']; self.ppq=o['ppq']
        self.t=list(accumulate((m['ticks'] for m in self.b),initial=0))
        self.s=list(accumulate((m['ticks']*60/self.ppq/m['bpm'] for m in self.b),initial=float(o['offset'])))
    def idx(self,t):return min(len(self.b)-1,max(0,bisect.bisect_right(self.t,t)-1))
    def sec(self,t):
        i=self.idx(t);return self.s[i]+(t-self.t[i])*60/self.ppq/self.b[i]['bpm']
    def tick(self,s):
        i=min(len(self.b)-1,max(0,bisect.bisect_right(self.s,s)-1))
        return round(self.t[i]+(s-self.s[i])*self.ppq*self.b[i]['bpm']/60)
    def pos(self,t):
        i=self.idx(t);return f'{i+1}+{t-self.t[i]}'

def text_question(e):
    # A reminder for the writer, never a verdict on the pitch.
    return bool(re.search(r'待核|存疑|待确认|未确认|不确定|音高不定|待复听|\b(?:uncertain|unverified|todo)\b',
                          str(e.get('comment','')),re.I))

def pending_action(e):
    return bool(e.get('hypothesis') or e.get('status')=='candidate' or text_question(e))

def check_target_curve(e,msg):
    # A written target must be reachable during its own syllable segment.
    # This bounds egregious contradictions, not intonation or perceptual onset.
    targets=e['targets']; points=e['bend']; duration=e['d']
    def at(x):
        if x<=points[0][0]:return points[0][1]
        for (a,v),(b,w) in zip(points,points[1:]):
            if x<=b:return v+(w-v)*(x-a)/(b-a)
        return points[-1][1]
    for i,(tick,n) in enumerate(targets):
        end=targets[i+1][0] if i+1<len(targets) else gate_ticks(duration,e['gate'])
        lo=tick/duration;hi=(end-1)/duration
        values=[at(lo),at(hi)]+[v for x,v in points if lo<x<hi]
        require(min(values)-.5<=n-e['n']<=max(values)+.5,
                f"{msg} 曲线未达到第 {i+1} 个字内目标 {n}，核对音高与落点")

def validate(o, *, mark_errors=None):
    """Check every action. The layer auditor collects mute errors in its normal report."""
    require(o.get('schema')=='bt/1','需要 bt/1 母稿。旧格式请先执行 convert')
    ref=o.get('referenceSeconds')
    if ref is not None:
        require(type(ref) in (int,float) and math.isfinite(ref) and 0<ref<=5400,'referenceSeconds 须为 0 到 5400 之间的正秒数')
    require(type(o['ppq']) is int and o['ppq']==960 and number(o['offset']) and 0<=o['offset']<=3600,'ppq 或 offset 超出范围')
    require(type(o['key']) is int and abs(o['key'])<=7,'key 须为调号升降数')
    for k in ('title','artist','edition','transcriber'):require(isinstance(o[k],str),k)
    require(0<len(o['bars'])<=15000,'空或超长时间轴')
    for i,b in enumerate(o['bars'],1):
        require(type(b['num']) is int and 0<b['num']<=255 and type(b['den']) is int and b['den'] in (1,2,4,8,16,32)
            and type(b['ticks']) is int and 0<b['ticks']<=3840*b['num']//b['den'] and number(b['bpm']) and 10<=b['bpm']<=600,f'小节 {i} 拍号、长度或速度非法')
    c=Clock(o); tracks={};ids=set();hands={};pending=[];alerts=[];count=collections.Counter()
    def require_next(old,new):
        if old and old.get('legatoToNext'):
            require(new is not None and old['t']+old['d']==new['t'] and old['fret']!=new['fret']
                    and not (old.get('dead') or new.get('dead')),
                    old['id']+' legatoToNext 需要同弦紧接的不同品位实音')
    for tr in o['tracks']:
        k=tr['id'];require(safeid(k) and k.lower() not in {s.lower() for s in tracks},f'轨道名无效或重复 {k}')
        require(tr['kind'] in ['guitar','bass','keys','drums','voice'] and type(tr['program']) is int and 0<=tr['program']<128 and isinstance(tr['name'],str) and tr['name'].strip(),k)
        require(number(tr.get('pan',0)) and -1<=tr.get('pan',0)<=1,k+' 声像须为 -1 到 +1')
        if tr['kind'] in ['guitar','bass']:
            require(3<=len(tr['tuning'])<=8 and all(type(n) is int and 0<=n<=127 for n in tr['tuning']),k+' 调弦')
        monitor=tr.get('monitor',1)
        require(type(monitor) in (int,float) and math.isfinite(monitor) and 0<monitor<=8,k+' monitor 需大于 0 且不超过 8')
        tracks[k]=tr
    require(tracks and o['events'],'没有演奏数据')
    for e in sorted(o['events'],key=lambda e:e['t']):
        ident=e['id'];t=e['t'];d=e['d'];k=e['track']
        msg=f'{ident} {k} m{c.pos(t)}'
        require(isinstance(ident,str) and ident and ident not in ids and k in tracks and isinstance(e['source'],str) and e['source'],msg+' ID 重复或缺来源')
        ids.add(ident);count[k]+=1
        kind=tracks[k]['kind']
        require('hand' not in e or (kind=='keys' and e['hand'] in ('L','R')),msg+' hand 仅键盘可用 L 或 R')
        for f in ('legatoToNext','staccato','accent'):
            require(isinstance(e.get(f,False),bool),msg+' '+f+' 需要布尔值')
        try:
            for f in ('dead','palmMute'):
                require(type(e.get(f,False)) is bool,msg+' '+f+' 技法须为布尔值')
            require(not (e.get('dead') and e.get('palmMute')),msg+' 闷击与有音高掌闷冲突')
            require(not (e.get('dead') or e.get('palmMute')) or kind in ('guitar','bass'),
                    msg+' 闷击或掌闷不属于此轨')
        except ValueError as exc:
            if mark_errors is None:
                raise
            mark_errors.append(str(exc))
        require(not e.get('legatoToNext') or kind in ('guitar','bass'),msg+' legatoToNext 仅供弦乐')
        if 'ghost' in e:require(kind=='drums' and type(e['ghost']) is bool,msg+' ghost 仅鼓件可用布尔值')
        require(isinstance(e.get('targets',[]),list) and (kind=='voice' or len(e.get('targets',[]))<=1),
                msg+' 只有人声支持多目标，弦乐请为各音指定独立弦品')
        require(all(type(e[f]) is int for f in ('n','t','d','v')) and 0<=t<t+d<=c.t[-1] and 0<=e['n']<=127 and 1<=e['v']<=127 and number(e['gate']) and 0<e['gate']<=1,msg+' 拍位/音高/力度/时值')
        check_playback(e,kind,msg)
        if tracks[k]['kind'] in ('guitar','bass'):
            u=tracks[k]['tuning'];s=e.get('string',0);f=e.get('fret',-1)
            require(type(s) is int and type(f) is int and 1<=s<=len(u) and 0<=f<=36 and u[-s]+f==e['n'],msg+' 弦品与实音不符')
            old=hands.get((k,s))
            require_next(old,e)
            if old:
                require(old['t']+old['d']<=t,msg+' 同弦占用 '+old['id'])
                gap=c.sec(t)-c.sec(release_tick(old))
                if gap<=0.05+1e-9 and abs(f-old['fret'])>=4:alerts.append([ident,'shift',round(gap*1000,2)])
            hands[k,s]=e
        if e.get('targets'):
            ts=e['targets']
            require(ts[0]==[0,e['n']] and all(type(q) is int and 0<=q<gate_ticks(d,e['gate']) and type(n) is int and 0<=n<128 for q,n in ts)
                and all(y[0]>x[0]for x,y in zip(ts,ts[1:])),msg+' 字内目标')
        if 'slide' in e:
            require(kind in ('guitar','bass') and e['slide'] in ('up','down'),msg+' slide 须为弦乐滑出方向 up/down')
        if 'bend' in e:
            curve=e['bend']
            require(isinstance(curve,list) and len(curve)>=2 and all(isinstance(q,list) and len(q)==2
                    and all(number(z) for z in q) and 0<=q[0]<=1 and abs(q[1])<=24 for q in curve)
                    and all(y[0]>x[0] for x,y in zip(curve,curve[1:])),msg+' 滑音曲线需要至少两个严格递增的位置')
        if 'curveIncludesTargets' in e:
            require(type(e['curveIncludesTargets']) is bool and (not e['curveIncludesTargets'] or
                    (kind=='voice' and e.get('bend') and len(e.get('targets',[]))>1)),
                    msg+' curveIncludesTargets 需要多目标人声的完整曲线')
            if e['curveIncludesTargets']:check_target_curve(e,msg)
        if 'bendTiming' in e:
            timing=e['bendTiming']
            require(kind in ('guitar','bass') and not e.get('slide') and e.get('bend') and e.get('bendTarget')!=0
                    and isinstance(timing,list) and len(timing) in (2,4) and all(type(x) is int and 0<=x<=60 for x in timing)
                    and all(a<b for a,b in zip(timing,timing[1:])),msg+' bendTiming 仅支持 2 或 4 个 0 到 60 的递增整数')
        if 'bendTarget' in e:
            n=e['bendTarget']
            require(kind in ('guitar','bass') and number(n) and (n==0 or
                    (not e.get('slide') and e.get('bend') and 0<n<=24 and abs(n-max(v for _,v in e['bend']))<=.5)),
                    msg+' bendTarget 需要对应的推弦曲线，检查目标半音与峰值')
        if pending_action(e):pending.append(ident)
    for old in hands.values():require_next(old,None)
    if 'layout' in o:
        from .notation import layout_settings
        layout_settings(o)
    return dict(events=len(ids),parts=dict(count),bars=len(c.b),end=c.s[-1],pending=pending,shiftWarnings=alerts,
                musicAcceptance='未验收',sha=hashobj(o))

def convert(x,meta):
    """Import first-generation note lists or layered action files. Never guess missing metadata."""
    if x.get('schema')=='bt/1':validate(x);return x,{}
    require('schema' not in x,'未知母稿版本')
    old='events' not in x and 'meter' in x
    g=x if old else x['grid']
    a,b=g['meter'];cnt=meta['count'];size=3840*a//b
    notes=[];tr=[];loss=[];fields=set()
    for key,v in x['tracks'].items():
        t=dict(meta['parts'][key],id=key,program=v['program'] if old else v[0])
        u=v['tuning'] if old else x['tuning'].get(key)
        if u:t.update(tuning=u[::-1])
        tr.append(t)
    if old:
        for k,v in x['tracks'].items():
            for group in v['events']:
                for z in group['notes']:
                    e=dict(id='legacy-'+str(len(notes)+1),track=k,source=k,t=240*group['at'],d=240*z.get('length',group['length']),
                         n=z['pitch'],v=z.get('velocity',80),gate=.94,status='candidate')
                    for name in ('string','fret'):
                        if name in z:e[name]=z[name]
                    fields.update(set(z)-{'pitch','length','velocity','string','fret'})
                    notes.append(e)
        loss.append('旧检测器的力度缺值以 80 试听，发声比例 .94。未映射字段与原始数据一起保留在私有源文件。')
    else:
        for i,x0 in enumerate(x['events'],1):
            e=x0.copy();e.update(id=e.pop('sourceId',f'import-{i}'),source=e.pop('sourceTrack',e['track']),
                    t=(e.pop('bar')-1)*size+e.pop('at')*240,d=e.pop('len')*240)
            if 'syllable'in e:e['lyric']=e.pop('syllable')
            if 'targets'in e:
                e['targets']=[[q*240,p] for q,p in e['targets']]
                if 'bend' in e and len(e['targets'])>1:e['curveIncludesTargets']=True
            if 'sweep'in e:e['sweep']=[[q*2,n,d*2,v] for q,n,d,v in e['sweep']]
            if e['track'] in x.get('tuning',{}) and e.get('bend') and re.search(r'\b(?:slide|gliss)\b', e.get('comment','').lower()):
                e['slide']='up' if e['bend'][-1][1]>0 else 'down'
            notes.append(e)
        loss.append('旧制版标记与回放控制保存在原件。扫奏时间从旧 480 PPQ 换算，滑奏文字只作方向提示。')
    bars=[dict(num=a,den=b,bpm=g['bpm'],ticks=size) for _ in range(cnt)]
    for tag in g.get('sections',[]):
        if isinstance(tag,dict) and 'bar'in tag and 1<=tag['bar']<=cnt:bars[tag['bar']-1]['label']=tag.get('label','')
    o={k:meta[k] for k in ['title','artist','edition','transcriber','key']}
    o.update(schema='bt/1',offset=g['offset'] if old else g['bar1_sec'],bars=bars,ppq=960,tracks=tr,events=notes)
    return o,dict(notes=loss,unmapped=sorted(fields),source=hashobj(x),basis='private historical snapshot',count=len(notes))
