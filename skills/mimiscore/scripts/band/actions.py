"""Questions from a score, and follow-up anchored in a recording outside the score."""
from collections import defaultdict, Counter
from itertools import combinations, groupby
import html
from .model import Clock, text_question, pending_action, sha, hashobj, number, require, validate


def guitar_actions(doc):
    clock=Clock(doc)
    guitars={tr['id'] for tr in doc['tracks'] if tr['kind']=='guitar'}
    return dict(policy='主动听辨推弦、滑音与直拨，核对弦品、到位、保持、释放和再拨。曲线不等于推弦，空表不表示没有推弦。细微控制交乐手。',
        positions=[dict(id=e['id'],part=e['track'],position=clock.pos(e['t']),seconds=clock.sec(e['t']),
                        base=e['n'],string=e['string'],fret=e['fret'],duration=e['d'],curve=e['bend'],
                        slide=e.get('slide'),target=e.get('bendTarget'),pending=pending_action(e))
                   for e in sorted(doc['events'],key=lambda x:x['t'])
                   if e['track'] in guitars and e.get('bend')])


def drum_collisions(notes):
    from .notation_xml import DRUMS,CYMBALS
    groups=defaultdict(set)
    for e in notes:
        n=e['n']
        head="circle-x" if n==46 else ("x" if n in CYMBALS else "normal")
        groups[DRUMS.get(n,("E",5)),head].add(n)
    return [sorted(g) for g in groups.values() if len(g)>1]


def prompts(doc):
    """No inference of accuracy from coincident events, absence, or note counts."""
    clock=Clock(doc)
    rows=defaultdict(list)
    flags=[]
    def ask(e,code,question,**extra):
        flags.append(dict(code=code,id=e['id'],part=e['track'],position=clock.pos(e['t']),
                          seekSeconds=clock.sec(e['t']),question=question,**extra))
    for e in sorted(doc['events'],key=lambda x:x['t']):
        rows[e['track']].append(e)
        if text_question(e):
            ask(e,'question-in-text','备注仍有疑问，核是否已解决。')
        if e.get('bend') and len(e.get('targets',[]))>1 and not e.get('curveIncludesTargets'):
            ask(e,'voice-curve','旧稿多目标与曲线并存，内部按目标生成。回原录核曲线是否已含全部目标，确认后另稿设置 curveIncludesTargets。')
        if e.get('slide') and not e.get('bend'):
            ask(e,'slide-direction','只有滑出方向。若听到确切落音，复核同弦、品位和再拨，勿自动连接下一音。')
    voices={}
    for tr in doc['tracks']:
        part=tr['id']
        notes=rows[part]
        if not notes:continue
        if tr['kind']=='drums':
            for pair in drum_collisions(notes):
                ask(next(e for e in notes if e['n'] in pair),'drum-symbol',
                    '鼓件可能共用谱位与符头。核对实际页，另附明确到小节和拍位的鼓件说明。',gm=pair)
        if tr['kind']=='voice':
            voices[part]=Counter((e['t'],e['d'],e.get('lyric','')) for e in notes)
            ask(notes[0],'voice-entry','跟唱换字，分别听弱起、渐强、低处滑入和目标音。另抽后段及同拍直入对照。')
        if tr['kind']!='guitar':continue
        pitched=[e for e in notes if not e.get('dead')]
        if pitched:
            ask(pitched[0],'guitar-entry','查独奏首句和再现。推弦、预推、滑音、直拨哪种有录音证据？',
                curves=sum(bool(e.get('bend')) for e in pitched))
        held={}
        for t,group in groupby(pitched,key=lambda e:e['t']):
            g=list(group)
            held={s:e for s,e in held.items() if e['t']+e['d']>t}
            if held:
                ask(g[0],'inner-strings','按弦逐根核续响和新拨，不跟着底鼓补整扫。',
                    writtenHeld=[e['id'] for e in held.values()],new=[e['id'] for e in g])
            held.update({e['string']:e for e in g})
    for a,b in combinations(voices,2):
        overlap=sum((voices[a]&voices[b]).values())
        if overlap:
            ask(rows[b][0],'voice-doubling','同字同拍同长度不能证明叠唱。核独立进入、抽空与异向运动，保留真实齐唱。',
                other=a,matched=overlap,counts=[len(rows[a]),len(rows[b])])
    return flags


def rehearsal(doc):
    """Player-facing numeric positions only. Never embed free-form evidence or IDs."""
    c=Clock(doc)
    from .notation_xml import is_pickup
    pickup=is_pickup(doc)
    positions=defaultdict(list); limits=defaultdict(set)
    def location(t):
        bar=c.idx(t)
        return f"谱{bar+1-int(pickup)}（{c.pos(t)}）" if pickup else c.pos(t)
    for e in sorted(doc['events'],key=lambda e:e['t']):
        t=e['t'];part=e['track']
        if pending_action(e):positions[part].append(location(t))
        if e.get('legatoToNext'):limits[part,'击勾弦按普通音发声，照谱连奏'].add(t)
        if e.get('slide') and not e.get('bend'):limits[part,'只记滑出方向，内部回听未模拟滑出'].add(t)
    lines=['<h2>试排待核</h2><p>弱起按谱面第 0 小节标记，括号内是含弱起的顺序编号。加号后为小节内 tick，每四分音符 960。合奏保留试排取舍，清单仅列母稿已标疑点。</p>']
    for tr in doc['tracks']:
        places=positions[tr['id']]
        if tr['kind']=='drums':
            notes=[e for e in doc['events'] if e['track']==tr['id']]
            for group in drum_collisions(notes):
                for n in group:
                    limits[tr['id'],f'共用符头，GM {n}'].update(e['t'] for e in notes if e['n']==n)
        if places:
            lines.append(f"<details><summary>{html.escape(tr['name'])} · {len(places)} 个待核动作</summary>"+
                         '、'.join(dict.fromkeys(places))+'</details>')
        for (part,message),ticks in limits.items():
            if tr['id']==part:
                lines.append(f"<details><summary>{html.escape(tr['name'])} · {message}</summary>"+
                             '、'.join(location(t) for t in sorted(ticks))+'</details>')
    return ''.join(lines)


def followup(recording,doc,log,before=None):
    """Validate scope and location, never mark a listening opinion as proved."""
    import soundfile as sf
    from .relisten import changes
    validate(doc)
    require(log.get('recording')==sha(recording) and log.get('master')==hashobj(doc),'原录或母稿已变化，另存复核')
    length=sf.info(recording).duration
    if before is not None:
        require(log.get('before')==hashobj(before),'修订前母稿不符')
    else:require(not log.get('before'),'请提供 --before')
    diff=changes(before,doc) if before is not None else {'changes':[]}
    musical={'added','removed','t','d','track','n','gate','v','hand','string','fret','bend','bendTarget','slide',
             'targets','attack','lyric','dead','staccato','expression','legatoToNext','sweep','accent','palmMute',
             'clock','curveIncludesTargets','track.tuning','track.program','track.kind','ghost','bendTiming'}
    changed={e['id'] for e in diff['changes'] if musical.intersection(e['fields'])}
    windows=defaultdict(list)
    for score in (before,doc):
        if score is None:continue
        c=Clock(score)
        for e in score['events']:windows[e['id']].append((c.sec(e['t']),c.sec(e['t']+e['d'])))
    result=[];seen=set();pending=[]
    require(isinstance(log.get('items'),list) and log['items'],'至少记录一项实际问题')
    for row in log['items']:
        key=row.get('key')
        require(isinstance(key,str) and key.strip() and key not in seen,'问题编号为空或重复')
        seen.add(key)
        decision=row.get('decision')
        require(decision in ('open','changed','rejected','limited'),key+' 处理方式无效')
        for field in ['question','observation','alternative','action']+([] if decision=='open' else ['check']):
            require(isinstance(row.get(field),str) and row[field].strip(),key+' 缺少 '+field)
        require(isinstance(row.get('span'),list) and len(row['span'])==2,key+' span 须为原录起止两秒数')
        a,b=row['span']
        require(number(a) and number(b) and 0<=a<b<=length,key+' 原录区间不符')
        ids=row.get('ids',[])
        require(isinstance(ids,list) and all(isinstance(i,str) and i in windows and
                any(start<b and a<end for start,end in windows[i]) for i in ids),key+' 动作不在所述区间')
        actual=sorted(changed.intersection(ids))
        if decision=='changed':require(actual,key+' 未发现对应演奏更改，请核两版和 ID')
        if decision in ('open','limited'):pending.append(key)
        result.append(dict(row,changed=actual))
    return dict(recording=log['recording'],master=log['master'],before=log.get('before'),
                items=result,unresolved=pending,scope='仅核指纹、位置及改动，不证明听过或修对。原答、复听、反证和用户验收另核。')
