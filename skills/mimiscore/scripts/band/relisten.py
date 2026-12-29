"""Locate edits on BOTH recording clocks. This never grants listening credit."""
from .model import Clock,validate,require,hashobj

def changes(a,b,part=None,bars=None,action=None):
    validate(a);validate(b)
    left,right=Clock(a),Clock(b)
    ta,tb=[{x['id']:x for x in doc['tracks']} for doc in (a,b)]
    ea,eb=[{x['id']:x for x in doc['events']} for doc in (a,b)]
    total=max(len(left.b),len(right.b))
    require(part is None or part in ta or part in tb,'未知声部')
    require(action is None or action in ea or action in eb,'未知动作')
    require(bars is None or 1<=bars[0]<=bars[1]<=total,'采用 clock.json 的 1 起始序号，检查起止顺序')
    def diff(x,y):
        return sorted(k for k in x.keys()|y.keys() if k not in x or k not in y or x[k]!=y[k])
    def span(c,e):
        if e is None:return None
        t=e['t'];end=t+e['d']
        return dict(part=e['track'],first=c.idx(t)+1,last=c.idx(end-1)+1,
                    start=c.sec(t),end=c.sec(end))
    def matches(s):
        return s and (not part or s['part']==part) and (not bars or (s['last']>=bars[0] and s['first']<=bars[1]))
    def times(c,e):
        # The two ends can coincide while interior beats move in opposite directions.
        t=e['t'];end=t+e['d']
        return [(j-t,c.sec(j)) for j in [t,*c.t[c.idx(t)+1:c.idx(end-1)+1],end]]
    tracks={k:diff(ta.get(k,{}),tb.get(k,{})) for k in ta.keys()|tb.keys()}
    order=list(ta)!=list(tb)
    def sides(tracks):
        return {k:i%2 for i,k in enumerate(k for k,t in tracks.items() if t['kind']=='guitar')}
    sa,sb=sides(ta),sides(tb)
    switched={k for k in sa.keys()&sb.keys() if sa[k]!=sb[k] and
              ('pan' not in ta[k] or 'pan' not in tb[k])}
    grid=[i+1 for i in range(total) if i>=len(left.b) or i>=len(right.b) or left.b[i]!=right.b[i]]
    events=[];ranges=[]
    for k in sorted(ea.keys()|eb.keys()):
        if action and k!=action:continue
        x,y=ea.get(k),eb.get(k)
        v,w=span(left,x),span(right,y)
        if not (matches(v) or matches(w)):continue
        fields=diff(x,y) if x and y else ['added' if y else 'removed']
        if x and y and times(left,x)!=times(right,y):fields.append('clock')
        if any(s and s['part'] in switched for s in (v,w)):fields.append('stereoSide')
        fields+=sorted({'track.'+f for s in (v,w) if s for f in tracks[s['part']]})
        if not fields:continue
        events.append(dict(id=k,fields=fields,before=v,after=w))
        for s in (v,w):
            if s:ranges.append((max(0,s['start']-2),s['end']+2))
    windows=[]
    for start,end in sorted(ranges):
        if windows and windows[-1]['end']>=start:
            windows[-1]['end']=max(end,windows[-1]['end'])
        else:windows.append(dict(start=start,end=end))
    return dict(before=hashobj(a),after=hashobj(b),part=part,bars=bars,action=action,
        changedRootFields=diff({k:v for k,v in a.items() if k not in ('bars','tracks','events')},
                               {k:v for k,v in b.items() if k not in ('bars','tracks','events')}),
        changedBars=grid,trackOrderChanged=order,changedTracks={k:v for k,v in sorted(tracks.items()) if v},
        changes=events,windows=windows,
        scope='两版动作的原录秒数并集，各留两秒。裁到实际文件时长，再按乐句扩展。两端任一符合筛选即保留。',
        validity='回听文件哈希改变须重新听审。片段仅供定位，不能继承旧答卷。全局增益、工具版本与制版另查。')
