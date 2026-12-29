"""Private work assignments and short handoffs. Never starts agents or writes a score."""
from collections import defaultdict
from .model import require,hashobj,sha,validate,number
from .actions import followup


def _names(values):
    require(isinstance(values,list) and all(isinstance(s,str) and s.strip()==s and s for s in values)
            and len(set(values))==len(values),'成员、声部和问题编号须非空、唯一')
    return values


def handoff(recording,doc,plan,*,previous=None,log=None,before=None,listener=None,answer=None,take=None):
    validate(doc)
    digest=sha(recording)
    require(plan['recording']==digest,'分工所用原录不符')
    people=plan['members']
    ids=_names([p['id'] for p in people])
    require(len(set(s.casefold() for s in ids))==len(ids),'成员代号不能只靠大小写区分')
    lead=plan['director']
    require(lead in ids,'缺总监')
    parts=[t['id'] for t in doc['tracks']]
    owners={}; checks=defaultdict(list);parents={};first={};route=defaultdict(list);warnings=[]
    sessions=set()
    for p in people:
        who=p['id']
        session=p.get('session')
        if session:
            require(isinstance(session,str) and session.strip()==session,'制作会话标识须为有效文字')
            sessions.add(session)
        parent=p.get('parent',None if who==lead else lead)
        require((who==lead and parent is None) or (who!=lead and parent in ids),'上级成员无效')
        parents[who]=parent
        note=p.get('first','')
        require(isinstance(note,str),'初听摘要应为文字')
        if note.strip():
            h=hashobj(note.strip())
            if h in first.values():warnings.append(who+' 初听文字重复，查是否受提示')
            first[who]=h
        else:warnings.append(who+' 缺初听摘要，不认定独立')
        for part in _names(p.get('owns',[])):
            require(part in parts and part not in owners,part+' 声部未知或多人主写')
            owners[part]=who
        for part in _names(p.get('checks',[])):
            require(part in parts,'复核声部不存在 '+part)
            require(owners.get(part)!=who,'自己主写不能算交叉检查 '+part)
            checks[part].append(who)
        for key in _names(p.get('dissent',[])):route[key].append(who)
    for who in ids:
        seen=set()
        while who!=lead:
            require(who not in seen,'分工循环')
            seen.add(who);who=parents[who]
    require(set(owners)==set(parts),'缺主写 '+str(sorted(set(parts)-set(owners))))
    prior_ids=set()
    carried=set()
    if previous is not None:
        require(previous.get('schema')=='bt-team/1' and previous['recording']==digest,'前次分工不属于本轮录音')
        require(all(first.get(k)==v for k,v in previous['first'].items()),'初听摘要被替换或移除，保留原答另记修订')
        prior_ids.update(previous['parents'])
        prior_ids.update(previous.get('priorMembers',[]))
        sessions.update(_names(previous.get('memberSessions',[])))
        carried.update(previous['unresolved'])
        carried.update(previous['unmapped'])
        for k,authors in previous['route'].items():
            for author in authors:
                if author not in route[k]:route[k].append(author)
    missing=[p for p in parts if not checks[p]]
    if missing:warnings.append('部分声部缺交叉检查，需另核')
    require(log is not None or before is None,'--before 须配合 --log')
    follow=followup(recording,doc,log,before) if log is not None else dict(unresolved=[],items=[])
    unmapped=sorted((set(route)|carried)-{q['key'] for q in follow['items']})
    if unmapped:warnings.append('有异议尚未进入本次处理记录')
    blind=None
    if any(a is not None for a in (listener,answer,take)):
        roster=prior_ids.union(ids,sessions)
        if answer and 'panel' in answer:
            from .panel import validate_record
            panel=validate_record(answer,list(roster))
            require(panel['listener']==listener,'听者与两段原答不符')
        else:warnings.append('旧式单段答卷仅供追溯，不能证明隔离或首答顺序')
        require(isinstance(listener,str) and listener.strip()==listener and listener and
                listener.casefold() not in {s.casefold() for s in roster} and answer and take,
                '另请未参与制作的听者，提供 --listener --answer --take')
        require(answer.get('recordHash')==hashobj({k:v for k,v in answer.items() if k!='recordHash'})
                and answer['mode']=='reported' and answer['answer'].strip(),'需本版完整原答')
        mapping=answer['mapping']; rendered=sha(take)
        require(mapping[0]['sha256']==digest and rendered!=digest,'题源与原录不符或原录冒充回放')
        matches=[r for r in mapping[1:] if r['sha256']==rendered]
        require(matches,'答卷与本次回听不符')
        if 'panel' in answer:
            from .panel import validate_sources
            validate_sources(answer,recording,take)
        ranges=[[r['start'],r['end']] for r in matches]
        import soundfile as sf
        limit=min(sf.info(recording).duration,sf.info(take).duration)
        require(all(number(a) and number(b) and 0<=a<b<=limit+.0002 and
                    a==mapping[0]['start'] and abs(b-mapping[0]['end'])<=.0002 for a,b in ranges),'切片区间错误')
        blind=dict(listener=listener,recordHash=answer['recordHash'],take=rendered,ranges=ranges,decision='pending')
        if len(matches)>1:warnings.append('相同回放重复出现，不能凭选择排名')
    else:warnings.append('未关联独立答卷，独立听审待办')
    return dict(schema='bt-team/1',recording=digest,master=hashobj(doc),plan=hashobj(plan),
                director=lead,parents=parents,priorMembers=sorted(prior_ids),memberSessions=sorted(sessions),
                owners=owners,checks=dict(checks),first=first,
                missingChecks=missing,route=dict(route),unmapped=unmapped,unresolved=follow['unresolved'],
                blind=blind,warnings=warnings,decision='pending',
                scope='仅核分工、登记和所给录音文件。不能证明身份、首听顺序、实际覆盖、稿件正确或回听来源。')
