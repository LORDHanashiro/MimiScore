"""Local evidence for a distributed transcription. No network, model or score writes."""
import unicodedata
from collections import defaultdict
from .model import safeid,sha,hashobj,require,number,validate,read,dump,Clock
from .team import handoff

# Only these fixed prompts and the assigned part ID enter a first-listen card.
JOBS={
    'director':'完整听原混，写下全曲音乐假设、反例与最容易误判的交接。只管框架、复听和裁决，勿兼主写或排错。',
    'coordinator':'只管任务边界、用量、依赖、版本与原始异议直达。分开初答和复核材料，缺岗位时排队，不代判音乐。',
    'technical':'一次接一项技术任务。只处理获准的下载、环境或音频故障。交回版本、指纹、时间基准和复跑命令。失败时只提交相关报错。',
    'support':'只接技术组的一张工单。交回输入版本、复现步骤、结果、风险和失败项。不要改谱。',
    'research':'确认版本后立即登记现成工程、GP 和分谱。首听前不发音符。首听后对照原录，说明可用范围和理由。',
    'analysis':'独立听曲式、重拍、低音、调性和乐器进退，核同型句变化。向总监指出另一种时间或归属解释。',
    'section':'听整组前后句。核相邻声部的进退和留白。检查上级和下级的判断。原样转交异议。不要代写。',
    'voice':'只管主唱，核唱词、起势、换字、换气、滑入与弱起，不按能量峰切碎长音。',
    'harmony':'只管伴唱。找独立进入、实际声部进行与收束，排除倍频、延时和主唱残留。',
    'lead':'只管主音吉他，区分直拨、滑奏和推弦，记起始弦品、音程、快慢、保持和释放。',
    'rhythm':'只管节奏吉他，分清掌根闷奏、闷击、短奏和放开，核内弦回拨与外弦延续。',
    'bass':'只管贝斯，听转位、低频持续、滑入、重音与鼓的分合，核指法。',
    'drums':'只管鼓手动作，区分同拍合击与连击、镲片开闭、过门、幽灵音和四肢可行性。',
    'keys':'只管键盘，听触键和尾音、左右手与换音色可行性，区分叠录和同一音的共鸣。',
    'strings':'只管弦乐，听线条起收、中低声部与独立运动。音色不能证明人数，保留与钢琴同时发声的层。',
    'other':'只管指定乐器的完整乐句，辨认独立发音、持音、装饰音、叠录与退出。',
    'specialist':'只复核指定疑点所在的完整乐句与相反例。保持独立意见，允许直接越级提交，不覆盖主写。',
    'merge':'只合并已确认的声部和统一时钟，照原样保留人工稿。版本冲突退回，不替乐手修改。',
    'audio':'只管试奏和逐轨回听，核实际起收、时钟和载体损失。记录无法表达的动作。',
    'gp':'只管 GP 导出及回读，核轨名、通道、音色、弦品和技法。软件实机结果另记。',
    'print':'只管总分谱制版，核 A4、五线与 TAB、技法范围、逐页换行和翻页。不能为排版删音。',
}
PLAYERS=set('voice harmony lead rhythm bass drums keys strings other'.split())
MUSIC=PLAYERS|{'director','analysis','section','specialist'}
CORE=('director','coordinator','technical','research','analysis','merge','audio','gp','print')
def folded(s):
    return unicodedata.normalize('NFKC',s).strip().casefold()
def text(s):
    return isinstance(s,str) and bool(s.strip())
def unique(values):
    return len({folded(x) for x in values})==len(values)

def draft(recording,run,parts):
    require(safeid(run) and parts,'需轮次代号和一项或多项 轨号=职责')
    members=[dict(id=k,role=k,session='') for k in CORE]
    for i,s in enumerate(parts,1):
        part,_,job=s.partition('=')
        require(safeid(part) and job in PLAYERS,'请指定 轨号=职责 '+s)
        members.append(dict(id='p'+str(i),role=job,owns=[part],session='',first=''))
    # Suggest nearby owners. The director may edit checks and group structure before locking.
    peers={'rhythm':'drums','lead':'rhythm','drums':'bass','bass':'drums','strings':'keys',
           'keys':'strings','voice':'harmony','harmony':'voice'}
    players=members[len(CORE):]
    for group,family in [('vocals',{'voice','harmony'}),('guitars',{'lead','rhythm'}),
                         ('pulse',{'bass','drums'}),('ensemble',{'keys','strings'})]:
        assigned=[p for p in players if p['role'] in family]
        if len(assigned)>1:
            members.append(dict(id=group,role='section',session=''))
            for p in assigned:p['parent']=group
    for i,p in enumerate(players):
        peer=next((a for a in players if a['role']==peers.get(p['role'])),None)
        if not peer:peer=players[(i+1)%len(players)] if len(players)>1 else members[4]
        peer.setdefault('checks',[]).extend(p['owns'])
    for p in members:
        if p['role'] in MUSIC:p['first']=''
    plan=dict(schema='bt-crew/1',run=run,recording=sha(recording),director='director',members=members)
    layout(plan)
    return plan

def layout(plan):
    require(plan['schema']=='bt-crew/1' and safeid(plan['run']),'需新版任务表及有效轮次')
    members=plan['members']
    ids=[p['id'] for p in members]
    require(all(safeid(s) for s in ids) and unique(ids),'成员代号无效或重复')
    people={p['id']:p for p in members}
    lead=plan['director']
    require(lead in people and people[lead]['role']=='director','指定音乐总监')
    for core in CORE:
        require(sum(p['role']==core for p in members)==1,'专人负责且不兼岗 '+core)
    owners={}; parents={}; peer=defaultdict(list)
    for i,p in people.items():
        job=p['role']
        require(job in JOBS,'未知职责 '+job)
        up=p.get('parent',lead if i!=lead else None)
        require((up is None and i==lead) or (i!=lead and up in people),'上级无效 '+i)
        parents[i]=up
        owns=p.get('owns',[])
        require(isinstance(owns,list) and len(owns)==int(job in PLAYERS),'主写只能独任一轨，其他岗位不主写 '+i)
        for part in owns:
            require(safeid(part) and part not in owners,'轨号重复或无效')
            owners[part]=i
            require(people[up]['role'] in ('director','section'),'主写交由组长或总监复听')
        if job=='section':
            require(people[up]['role'] in ('director','section'),'组长须向音乐上级交接')
        if job=='support':
            require(people[up]['role']=='technical' and text(p.get('ticket')),'技术助手只接技术组的单项工单')
        checks=p.get('checks',[])
        require(isinstance(checks,list) and len(set(checks))==len(checks),'复核范围重复')
        for part in checks:
            require(job in MUSIC and part not in owns,'自己主写或非听写岗位不能交叉签字 '+i)
            peer[part].append(i)
    require(owners and unique(owners) and set(peer)<=set(owners),'缺主写或复核轨道不明')
    def ancestors(who):
        seen=[]
        while who!=lead:
            require(who not in seen,'分工循环')
            seen.append(who)
            who=parents[who]
        return seen+[lead]
    family={i:ancestors(i) for i in ids}
    routes={}
    for part,owner in owners.items():
        line=family[owner]
        # Review in both directions. A supervisor or their assistant cannot fill the peer seat.
        outside=[i for i in peer[part] if i not in line and owner not in family[i]]
        require(outside,part+' 缺独立相邻复核')
        routes[part]={owner:'up',**{p:'supervise' for p in line[1:]}}
        for i in peer[part]:
            routes[part].setdefault(i,'peer' if i in outside else 'specialist')
    return people,owners,routes

def brief(recording,plan,out):
    require(sha(recording)==plan['recording'],'原录不符')
    people,owners,routes=layout(plan)
    out.mkdir(exist_ok=False,parents=True)
    for ident,p in people.items():
        role=p['role']
        title='工位 '+ident+' · '+role
        if p.get('owns'):title+=' · '+p['owns'][0]
        if role=='section':
            title+=' · '+', '.join(a['id'] for a in people.values() if a.get('parent')==ident)
        lines=[title,'任务',JOBS[role]]
        if role=='support':lines+=['工单',p['ticket']]
        if role in MUSIC:
            lines+=['输入','只看本卡和指定原混。先独立听全曲。按整句记录拍位、动机、声部进退和空白。',
                    '输出','先在本工位保存首答。写原录秒数、判断、另一种解释和未决编号。已见提示或无法听音时如实说明。']
        else:
            lines+=['输入','只看协调员为本任务指定的版本。','输出','交付本岗文件、指纹、失败项和下一步。']
        lines+=['交接','保留旧稿。缺输入或权限时标明缺项。交回结果后停下。不要代办其他岗位。']
        (out/(ident+'.txt')).write_text('\n'.join(lines)+'\n',encoding='utf8')
    return dict(count=len(people),owners=owners,scope='只分发对应单卡，另给中性录音。严禁用这些卡派独立盲听。')

def freeze(recording,plan):
    require(sha(recording)==plan['recording'],'首听原录不符')
    people,owners,routes=layout(plan)
    sessions={i:p.get('session') for i,p in people.items()}
    require(all(text(s) and s==s.strip() for s in sessions.values()) and unique(sessions.values()),
            '登记各岗位实际会话，缺席或同会话兼任不得签独立分工')
    first={}
    for i,p in people.items():
        if p['role'] in MUSIC:
            note=p.get('first')
            require(text(note),'缺独立首听 '+i)
            first[i]=hashobj(folded(note))
    require(len(set(first.values()))==len(first),'首听重复，须确认来源')
    stable=[{k:v for k,v in p.items() if k!='dissent'} for p in plan['members']]
    initial={}
    for i,p in people.items():
        keys=p.get('dissent',[])
        require(isinstance(keys,list) and all(text(k) and k.strip()==k for k in keys)
                and len(set(keys))==len(keys),i+' 异议须为唯一编号数组')
        initial[i]=list(keys)
    return dict(schema='bt-lock/1',run=plan['run'],recording=plan['recording'],director=plan['director'],
                sessions=sessions,first=first,owners=owners,roles=hashobj(stable),routes=routes,initial=initial)

def _match_roles(doc,people,owners):
    allowed={'voice':'voice','harmony':'voice','lead':'guitar','rhythm':'guitar',
             'drums':'drums','bass':'bass','keys':'keys','strings':'keys'}
    require(set(owners)=={t['id'] for t in doc['tracks']},'母稿分轨不符')
    for t in doc['tracks']:
        job=people[owners[t['id']]]['role']
        require(job=='other' or allowed.get(job)==t['kind'],t['id']+' 主写职责与声部不符')
        if job=='strings':
            require(t['program'] in (40,41,42,43,44,45,48,49,50,51),'弦乐轨不能仅靠名称认定')

def fragment(doc,part,plan):
    clock=hashobj({k:doc[k] for k in ['ppq','bars','offset','key']})
    return dict(run=plan['run'],recording=plan['recording'],clock=clock,
                track=next(t for t in doc['tracks'] if t['id']==part),
                events=sorted((e for e in doc['events'] if e['track']==part),key=lambda e:e['id']))

def parts(doc,plan,out,*,root):
    validate(doc)
    people,owners,_=layout(plan)
    _match_roles(doc,people,owners)
    out.mkdir(parents=True,exist_ok=False)
    for part,owner in owners.items():
        dump(out/'parts'/part/'data'/'v1.json',fragment(doc,part,plan))
        dump(out/'spec'/(part+'.json'),dict(run=plan['run'],recording=plan['recording'],task=part,author=owner,
                                         rev=1,next='',dissent=[]))
    folders={k:(out/'parts'/k).relative_to(root).as_posix() for k in owners}
    dump(out/'manifest.json',dict(run=plan['run'],recording=plan['recording'],owners=owners,folders=folders))
    return dict(parts=len(owners),scope='候选，先让每位主写对照自己的原稿，确认后独立递交。')

def _snapshot(root,recording,doc,plan,lock,manifest,ledger):
    from .exchange import review
    from .layers import inspect_layers
    validate(doc)
    current=freeze(recording,plan)
    require(dict(current,initial=lock['initial'])==lock,'首听、人员、职责或录音改变，重查交接')
    require(all(set(lock['initial'][k])<=set(v) for k,v in current['initial'].items()),'首听异议不得删除')
    require(manifest['owners']==lock['owners'] and manifest['run']==lock['run']
            and manifest['recording']==lock['recording'],'交接清单分工或录音不符')
    _match_roles(doc,layout(plan)[0],lock['owners'])
    batch=review(root,manifest)
    require(batch['ok'],'先查交接单 '+str(batch['errors'][:5]))
    for k,row in batch['selected'].items():
        f=root/row['payload']
        require(hashobj(read(f))==hashobj(fragment(doc,k,plan)) and sha(f)==row['payloadHash'],k+' 上交动作、轨道或时钟与合稿不符')
    layers=inspect_layers(recording,doc,ledger)
    # The source layer may have a different owner from the final player.
    people={p['id']:p for p in plan['members']}
    for layer,who in layers['owners'].items():
        require(who in people and people[who]['role'] in PLAYERS|{'specialist','section'},layer+' 原始层未交给音乐岗位')
    require(layers['ok'],'原层核查失败 '+str(layers['errors'][:6]))
    stamp=dict(run=lock['run'],recording=lock['recording'],master=hashobj(doc),lock=hashobj(lock),
               ledger=hashobj(ledger),manifest=hashobj(manifest),batch=hashobj(batch))
    return stamp,batch,layers

DUTY={'up':'主写先核上级的时间、和声或归属假设，写一处能推翻它的检验。',
      'supervise':'上级直接听主写对应的原句，查相似段例外和整组收束。总监核音乐，不代写。',
      'peer':'相邻岗位对照同处原录，查两人是否重复记音、遗漏或误判同一重拍。',
      'specialist':'对这一轨的专项问题给出独立反证，保留不同意见。'}
def _rows(lock):
    return {(who,part):kind for part,seats in lock['routes'].items() for who,kind in seats.items()}

def _forms(stamp,doc,plan,lock,ledger):
    people={p['id']:p for p in plan['members']}
    director=lock['director']
    clock=Clock(doc)
    times={e['id']:clock.sec(e['t']) for e in doc['events']}
    focus={}
    for layer in ledger['layers']:
        part=layer.get('part')
        if part and layer.get('ids') and part not in focus:
            event=layer['ids'][0]
            focus[part]=dict(cue=layer['span'],anchor=times[event],event=event,source=layer['id'])
    def claim(person,part):
        claims=people[person].get('claims',{})
        require(isinstance(claims,dict),'请按轨号填写假设 '+person)
        value=claims.get(part,people[person]['first'])
        require(text(value),person+' 缺可复核的首听判断 '+part)
        return dict(by=person,statement=value)
    forms=defaultdict(list)
    for (who,part),kind in _rows(lock).items():
        require(part in focus,part+' 缺代表句。先登记本轨原层和动作。')
        owner=lock['owners'][part]
        parent=people[who].get('parent',director)
        subject=parent if kind=='up' else owner
        row=dict(part=part,kind=kind,request=DUTY[kind],owner=owner,
                 test=claim(subject,part),span=[],observation='',counter='',dissent=[],**focus[part])
        if kind=='supervise' and who!=director:
            row.update(upper=claim(parent,part),upcheck='')
        forms[who].append(row)
    result={}
    for who,rows in forms.items():
        result[who]=dict(stamp=stamp,by=who,session=lock['sessions'][who],rows=rows,
                         clock=fragment(doc,rows[0]['part'],plan)['clock'],
                         submit='reviews/'+who+'.json',dissentTo=director)
    return result

def stage(root,recording,doc,plan,lock,manifest,ledger,out):
    stamp,_,_=_snapshot(root,recording,doc,plan,lock,manifest,ledger)
    forms=_forms(stamp,doc,plan,lock,ledger)
    out.mkdir(parents=True,exist_ok=False)
    (out/'cues').mkdir()
    for who,form in forms.items():
        lines=['只听指定原录。听完整句及前后接句。按编号写下动作、留白与不确定处。先交原答。',
               '录音 '+stamp['recording'],'单位为原录秒。']
        slots=defaultdict(list)
        for i,row in enumerate(form['rows'],1):
            slots[tuple(row['cue'])].append(str(i))
        lines.append('同一时段只交一份听记。收到复核表后再按编号逐项回答。')
        lines.extend(f"{', '.join(indices)}. {a:.3f} – {b:.3f}" for (a,b),indices in slots.items())
        (out/'cues'/(who+'.txt')).write_text('\n'.join(lines)+'\n',encoding='utf8')
        dump(out/(who+'.json'),form)
    return dict(workers=len(forms),reviews=len(_rows(lock)),stamp=stamp)

def _read_reviews(folder,stamp,lock,length,doc,plan,ledger):
    forms=_forms(stamp,doc,plan,lock,ledger)
    wanted=_rows(lock)
    expected={who+'.json' for who,_ in wanted}
    actual={p.name for p in folder.iterdir()}
    require(actual==expected,'复核文件不符 missing='+str(sorted(expected-actual))+' extra='+str(sorted(actual-expected)))
    hashes={}; spans=defaultdict(list); seen=set(); dissent=defaultdict(set)
    for file in sorted(folder.iterdir()):
        require(file.is_file() and not file.is_symlink() and
                not getattr(file.lstat(),'st_file_attributes',0)&1024,'复核材料不可是链接')
        who=file.stem
        obj=read(file)
        require(obj['by']==who and obj['stamp']==stamp and obj['session']==lock['sessions'][who],
                who+' 复核所用稿件、提交或人员已改变')
        template=forms[who]
        require(dict(obj,rows=[])==dict(template,rows=[]) and len(obj['rows'])==len(template['rows']),
                who+' 复核交接或行数改变')
        hashes[who]=hashobj(obj)
        for row,task in zip(obj['rows'],template['rows']):
            part=row['part']; key=(who,part)
            require(key in wanted and row['kind']==wanted.pop(key),who+' 复核职责不符或重复')
            fields=['span','observation','counter','dissent']
            if 'upper' in task:
                fields.append('upcheck')
                evidence=row.get('upcheck')
                require(text(evidence) and folded(evidence) not in
                        {folded(row.get(k) or '') for k in ('observation','counter')} and
                        folded(evidence)!=folded(task['upper']['statement']),who+' 缺对上级判断的独立回查 '+part)
            require(hashobj({**row,**{k:task[k] for k in fields}})==hashobj(task),
                    who+' 派工、共同听段或假设改变 '+part)
            span=row['span']
            require(isinstance(span,list) and len(span)==2 and all(map(number,span))
                    and 0<=span[0]<span[1]<=length+.0002,who+' 缺有效原录区间 '+part)
            require(span[0]<=task['anchor']<span[1],who+' 未覆盖共同核对的动作 '+part)
            spans[part].append(span)
            note=row['observation']; counter=row['counter']
            require(text(note) and text(counter) and folded(note)!=folded(counter),who+' 要写实听与反证 '+part)
            evidence=(folded(note),folded(counter))
            require(evidence not in seen,who+' 复核记录与另一份相同，需独立复听')
            seen.add(evidence)
            require(isinstance(row['dissent'],list) and all(map(text,row['dissent'])),'异议须为编号列表')
            dissent[who].update(row['dissent'])
    require(not wanted,'复核缺项 '+str(sorted(wanted)))
    clock=Clock(doc)
    windows=defaultdict(list)
    for e in doc['events']:
        windows[e['track']].append((clock.sec(e['t']),clock.sec(e['t']+e['d'])))
    for part,regions in spans.items():
        begin=max(a for a,b in regions)
        end=min(b for a,b in regions)
        require(begin<end,part+' 主写、上级与相邻复核没有共同听段')
        require(any(x<end and y>begin for x,y in windows[part]),part+' 共同听段没有本轨动作，另选代表句，留白另查')
    return hashes,dissent

def audit(root,recording,doc,plan,lock,manifest,ledger,folder,*,previous=None,log=None,before=None,answer=None,take=None):
    import soundfile as sf
    from .pipeline import status
    from .panel import validate_record
    stamp,batch,layers=_snapshot(root,recording,doc,plan,lock,manifest,ledger)
    checks,notes=_read_reviews(folder,stamp,lock,sf.info(recording).duration,doc,plan,ledger)
    old=None; sessions=set(lock['sessions'].values())
    origins={row['id']:hashobj({k:row[k] for k in ('owner','span','role','observation','alternative')})
             for row in ledger['layers']}
    if previous is not None:
        require(previous.get('schema')=='bt-crew-review/1' and previous['stamp']['run']==lock['run']
                and previous['stamp']['lock']==stamp['lock'] and
                previous.get('recordHash')==hashobj({k:v for k,v in previous.items() if k!='recordHash'}),
                '上一份协作报告有变或非本轮')
        old=previous['team']
        for part,prior in previous['pins'].items():
            cur=batch['selected'][part]
            require(cur['rev']>=prior['rev'] and any(
                item.get('recordHash')==prior['recordHash'] and item.get('rev')==prior['rev']
                for item in batch['received'].values()),part+' 不得遗失上一版交接')
        require(all(origins.get(key)==value for key,value in previous['origins'].items()),
                '原始层消失或原答改变。保留原行，修改去向和理由。新发现另编编号')
    people=[]
    for p in plan['members']:
        ident=p['id']
        reviewed=[k for k,x in lock['routes'].items() if ident in x and x[ident]!='up']
        people.append(dict(p,checks=reviewed,dissent=sorted(notes[ident]|set(p.get('dissent',[])))))
    names=list(sessions)+list(lock['sessions'])
    args={}
    reasons=[]; blind=None
    if answer is not None or take is not None:
        require(answer is not None and take is not None,'答卷与试听目录须成对提供')
        panel=validate_record(answer,names)
        checked=status(take,True)
        job=read(take/'plan.json')
        require(checked['mode'] in ('preview','export') and checked['input']==stamp['master'] and
                not job.get('mute') and not job.get('plain'),'需要同母稿完整全轨试听')
        args=dict(listener=panel['listener'],answer=answer,take=take/'02_audio/wav/mix.wav')
        blind=dict(first=panel['firstHash'],session=panel['session'],plan=hashobj(job))
    else:reasons.append('无合格的两阶段独立听审证据')
    team=handoff(recording,doc,dict(plan,members=people),previous=old,log=log,before=before,**args)
    # Exchange dissent must reach the director even if removed from a later revision.
    handled={q['key'] for q in log['items']} if log else set()
    issues=sorted(set(team['unresolved'])|set(team['unmapped'])|(set(batch['unresolved'])-handled))
    if issues:reasons.append('异议仍待核实或未登记处理')
    if layers['unresolved']:reasons.append('原始层去向或缩编待核')
    missing=sorted(set(lock['owners'])-set(layers['parts'].values()))
    if missing:reasons.append('缺代表性原层证据 '+str(missing))
    # Non-hearing staff have no listening assignment in this protocol.
    team['warnings']=[msg for msg in team['warnings'] if not any(
        msg==p['id']+' 缺初听摘要，不认定独立' for p in people if p['role'] not in MUSIC)]
    report=dict(schema='bt-crew-review/1',stamp=stamp,reviewHashes=checks,team=team,issues=issues,
                layers=layers['owners'],origins=origins,layerPending=layers['unresolved'],losses=layers['losses'],
                pins={k:dict(rev=v['rev'],recordHash=v['recordHash']) for k,v in batch['selected'].items()},
                panel=blind,ok=not reasons,blockers=reasons,decision='blocked' if reasons else 'director-pending',
                scope='只核登记、抽查区间与材料关联。未认证身份、实际听感、全曲覆盖、载体表现或用户验收。')
    return dict(report,recordHash=hashobj(report))
