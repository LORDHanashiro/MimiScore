"""Local two-stage listening. Receipts check consistency, never human perception."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import math
import re
import secrets
import struct
import tempfile
import unicodedata

from .analysis import RATE, blind, check_packet
from .model import hashobj, number, require, sha


TASK = {
    'Q': ('只听本次收到的 Q 音频。按编号顺序听，连续片段可能重叠。\n'
          '用自己的话描述整句的律动、走向和你听到的各声部进退。标出片段编号、实听秒数范围和依据。\n'
          '写下不确定处、可能的其他解释及任何事先见过的相关提示。听不到就说明原因并停下。\n'
          '只交原答。不要查资料、读其他文件或猜测出题意图。\n'),
    'R': ('沿用已提交的原答。依次听每组 R 音频，同组连续片段可能重叠。\n'
          '分别对照 Q，描述整句及各声部相同和不同的地方，标出编号、实听秒数范围和依据。\n'
          '所有组都可能与 Q 有差异。不必选优。写下不能区分的地方、其他解释和新见到的提示。\n'
          '听不到就说明原因。不要查资料、读其他文件或修改原答。\n'),
}


def _digest(data):
    return sha256(data).hexdigest()


def _fingerprint(value):
    return isinstance(value,str) and re.fullmatch('[0-9a-f]{64}',value)


def _plain(path):
    require(path.exists() and not path.is_symlink() and not getattr(path.lstat(),'st_file_attributes',0) & 1024,
            '题目、切片或回执缺失或为链接')
    return path


def _verify_map(rows):
    require(isinstance(rows,list) and len(rows)>=2,'需要 Q 与至少一组 R')
    for i,row in enumerate(rows):
        label = f'R{i}' if i else 'Q'
        require(isinstance(row,dict) and row.get('label')==label and _fingerprint(row.get('sha256')),
                '匿名映射或文件指纹无效')
        require(isinstance(row.get('file'),str) and row['file'] and number(row.get('gain')) and row['gain']>0,
                '匿名映射缺少来源或增益')
        a,b = row.get('start'),row.get('end')
        require(number(a) and number(b) and 0<=a<b and abs(b-a)<=300.000001 and
                a==rows[0]['start'] and abs(b-rows[0]['end'])<=.0002,'各组应取同一段原录时间')
        channels=row.get('channels')
        frames=round((b-a)*RATE)
        require(type(channels) is int and channels in (1,2) and frames>0,'切片声道或区间无效')
        names={f'{label}-{j:02}.wav' for j in range(math.ceil(frames/(16*RATE)))}
        clips=row.get('clips')
        require(isinstance(clips,dict) and set(clips)==names and all(_fingerprint(h) for h in clips.values()),
                '切片编号或指纹不完整')


def _packet(packet):
    reveal=_plain(packet/'reveal.json')
    folder=_plain(packet/'anonymous')
    digest=sha(reveal)
    rows=json.loads(reveal.read_bytes())
    _verify_map(rows)
    # Only the canonical PCM output of blind may be sent. Exclude WAV tags,
    # extra chunks, alternate names and links even if their hashes were listed.
    for row in rows:
        frames=round((row['end']-row['start'])*RATE)
        channels=row['channels']
        align=channels*2
        for j,name in enumerate(sorted(row['clips'])):
            length=min(17*RATE,frames-j*16*RATE)*align
            header=struct.pack('<4sI8sIHHIIHH4sI',b'RIFF',length+36,b'WAVEfmt ',16,1,
                               channels,RATE,RATE*align,align,16,b'data',length)
            src=_plain(folder/name)
            require(src.is_file() and src.stat().st_size==length+44,'匿名切片含附加信息或时长错误')
            with src.open('rb') as f:
                require(f.read(44)==header,'须用 blind 生成标准匿名 WAV')
    require(check_packet(packet)==rows and sha(reveal)==digest,'制题中映射改变，请重新制题')
    return rows,digest


def _id(value):
    return (isinstance(value,str) and bool(value) and value.strip()==value and
            all(unicodedata.category(c)[0]!='C' for c in value))


def _name(value):
    return unicodedata.normalize('NFKC',value).casefold()


def _receipt(rows,digest,stage,listener,serial,**bindings):
    require(_id(listener) and isinstance(serial,str) and re.fullmatch('[0-9a-f]{32}',serial),
            '听者或发题编号缺失')
    clips={k:h for row in (rows[:1] if stage=='Q' else rows[1:]) for k,h in row['clips'].items()}
    return dict(schema='bt-panel/1',stage=stage,serial=serial,listener=listener,packet=digest,
                mappingHash=hashobj(rows),files=clips|{'TASK.txt':_digest(TASK[stage].encode())},**bindings)


def _bytes(receipt):
    return (json.dumps(receipt,ensure_ascii=False,sort_keys=True,indent=1)+'\n').encode()


def _write(file,data):
    with file.open('xb') as f:
        f.write(data)


def _publish(packet,out,receipt,question=None):
    require(not out.resolve().is_relative_to(packet.resolve()) and
            (question is None or not out.resolve().is_relative_to(question.resolve())),
            '发题目录应与题包及其他轮次分开')
    out.mkdir(parents=True,exist_ok=False)
    if question is not None:
        # Claim the question once before making any comparison clip available.
        try:
            _write(question/'commit.json',_bytes(receipt))
        except FileExistsError:
            raise ValueError('此 Q 已锁定原答，不能重发') from None
    _write(out/'receipt.json',_bytes(receipt))
    send=out/'send'
    send.mkdir()
    for name,h in receipt['files'].items():
        data=(TASK[receipt['stage']].encode() if name=='TASK.txt'
              else _plain(packet/'anonymous'/name).read_bytes())
        require(_digest(data)==h,'出题时切片改变，停止发送')
        _write(send/name,data)
    return dict(stage=receipt['stage'],clips=len(receipt['files'])-1,send='send',private='receipt.json')


def _check_stage(folder,rows,digest,stage,listener,**bindings):
    data=_plain(folder/'receipt.json').read_bytes()
    raw=json.loads(data)
    require(isinstance(raw,dict),'回执无效')
    receipt=_receipt(rows,digest,stage,listener,raw.get('serial'),**bindings)
    require(data==_bytes(receipt),'题包、听者、原答或回执已改变')
    send=_plain(folder/'send')
    files=receipt['files']
    require({f.name for f in send.iterdir()}==set(files) and
            all(_plain(send/n).is_file() and sha(send/n)==h for n,h in files.items()),
            '发送目录有夹带、缺件或改件')
    return receipt


def _compact(text):
    return ''.join(c for c in unicodedata.normalize('NFKC',text)
                   if not c.isspace() and unicodedata.category(c)!='Cf')


def _answer_text(text):
    require(isinstance(text,str) and '\0' not in text,'须保存 UTF-8 原答')
    content=_compact(text)
    for task in TASK.values():
        content=content.replace(_compact(task),'')
    require(content,'原答不能为空或仅含发题任务原文')


def _reply(path,*private):
    require(not any(path.resolve().is_relative_to(folder.resolve()) for folder in private),
            '答卷须另存于题包和发题目录之外')
    data=_plain(path).read_bytes()
    text=data.decode('utf-8-sig')
    _answer_text(text)
    return text,_digest(data)


def open_question(packet:Path,out:Path,listener:str):
    rows,digest=_packet(packet)
    return _publish(packet,out,_receipt(rows,digest,'Q',listener,secrets.token_hex(16)))


def open_comparison(packet:Path,question:Path,first:Path,out:Path,listener:str):
    rows,digest=_packet(packet)
    q=_check_stage(question,rows,digest,'Q',listener)
    require(not (question/'commit.json').exists(),'此 Q 已锁定原答，不能重发')
    _,first_hash=_reply(first,packet,question,out)
    r=_receipt(rows,digest,'R',listener,secrets.token_hex(16),questionHash=hashobj(q),firstHash=first_hash)
    return _publish(packet,out,r,question)


def _roster(members):
    return isinstance(members,list) and bool(members) and all(_id(m) for m in members)


def _reasons(identity,first,answer):
    reasons=[]
    if set(identity) - {'listener','session','participants','kind','context','isolated','inherited','informed','audio'}:
        reasons.append('存在未核对的身份声明，请检查字段')
    session=identity.get('session')
    participants=identity.get('participants')
    if not _id(session):
        reasons.append('缺真实会话标识')
    if not _roster(participants):
        reasons.append('缺制作成员及会话名单')
    elif _id(session) and {_name(identity['listener']),_name(session)} & {_name(m) for m in participants}:
        reasons.append('听者代号或会话与制作成员重合')
    if identity.get('kind') not in ('human','new-session'):
        reasons.append('子代理可能继承用户提示，或听者来源未核实')
    context=identity.get('context')
    if identity.get('isolated') is not True or not isinstance(context,str) or not context.strip():
        reasons.append('缺少隔离核对或可见材料记录')
    if identity.get('inherited') is not False:
        reasons.append('继承提示或未排除继承')
    if identity.get('informed') is not False:
        reasons.append('已知情或未核实知情情况')
    if identity.get('audio') is not True:
        reasons.append('无法确认实际听到音频')
    if _compact(first)==_compact(answer):
        reasons.append('两轮回答相同，须复核是否完成比较')
    return reasons


def _build(rows,digest,q,r,first,first_hash,answer,answer_hash,identity):
    reasons=_reasons(identity,first,answer)
    panel=dict(listener=identity['listener'],session=identity.get('session'),identity=deepcopy(identity),
               identityHash=hashobj(identity),
               first=first,firstHash=first_hash,answerHash=answer_hash,question=q,comparison=r,
               independent=not reasons,reasons=reasons)
    record=dict(mapping=rows,packet=digest,answer=answer,panel=panel,spatial=False,decision='pending',
                mode='reported' if identity.get('audio') is True else 'unavailable')
    return dict(record,recordHash=hashobj(record))


def finish(packet:Path,question:Path,first:Path,comparison:Path,answer:Path,identity:dict):
    require(isinstance(identity,dict) and _id(identity.get('listener')),'缺听者身份记录')
    listener=identity['listener']
    rows,digest=_packet(packet)
    q=_check_stage(question,rows,digest,'Q',listener)
    first_text,first_hash=_reply(first,packet,question,comparison)
    r=_check_stage(comparison,rows,digest,'R',listener,questionHash=hashobj(q),firstHash=first_hash)
    require(_plain(question/'commit.json').read_bytes()==_bytes(r),'首答锁定记录已改变')
    answer_text,answer_hash=_reply(answer,packet,question,comparison)
    return _build(rows,digest,q,r,first_text,first_hash,answer_text,answer_hash,identity)


def _check_text(text,digest):
    _answer_text(text)
    require(digest in (_digest(text.encode()),_digest(text.encode('utf-8-sig'))),'原答指纹不匹配')


def validate_sources(record,recording:Path,take:Path):
    """Recreate Q and all occurrences of the supplied take. No claim about other R sources."""
    rows=record.get('mapping') if isinstance(record,dict) else None
    _verify_map(rows)
    q=rows[0]
    rendered=sha(take)
    require(q['sha256']==sha(recording) and rendered!=q['sha256'],'盲听原录或回放来源不符')
    matches=[r for r in rows[1:] if r['sha256']==rendered]
    require(matches,'未找到本次回放对应的匿名切片')

    def same(row,rebuilt):
        # A single candidate is always called R1 in the rebuilt packet.
        expected={row['label']+name[len(rebuilt['label']):]:h for name,h in rebuilt['clips'].items()}
        return (all(row[k]==rebuilt[k] for k in ('sha256','start','end','channels','gain')) and
                row['clips']==expected)

    # blind stores actual resampled lengths, not the originally requested sample
    # count. Low-rate sources may round down by a sample on the source clock.
    import soundfile as sf
    info=[sf.info(p) for p in (recording,take)]
    start=q['start']
    frames=max(round((r['end']-start)*RATE) for r in (q,*matches))
    limit=min([300*RATE]+[round((s.duration-start)*RATE) for s in info])
    extra=min(math.ceil(RATE/s.samplerate) for s in info)
    with tempfile.TemporaryDirectory() as temp:
        for count in range(frames,min(limit,frames+extra)+1):
            expected=[]
            for s in info:
                read_frames=min(s.frames-int(start*s.samplerate),int((count/RATE)*s.samplerate))
                expected.append(min(count,math.ceil(read_frames*RATE/s.samplerate)))
            if expected!=[round((r['end']-start)*RATE) for r in (q,matches[0])]:
                continue
            rebuilt=Path(temp)/'packet'
            blind([recording,take],rebuilt,start,count/RATE,0)
            source,candidate=check_packet(rebuilt)
            require(same(q,source) and all(same(r,candidate) for r in matches),
                    '按原录与本次回放重建的匿名切片、增益或区间不符')
            return [q['label']]+[r['label'] for r in matches]
    raise ValueError('匿名切片长度与原录或本次回放不符')


def validate_record(record,participants):
    """Validate a saved record against the current production roster. No filesystem trust implied."""
    try:
        require(_roster(participants),'缺当前制作成员与真实会话标识')
        panel=record['panel']
        who=panel['identity']
        listener=who['listener']
        rows=record['mapping']
        digest=record['packet']
        require(_fingerprint(digest),'盲听题包指纹无效')
        _verify_map(rows)
        q=_receipt(rows,digest,'Q',listener,panel['question']['serial'])
        r=_receipt(rows,digest,'R',listener,panel['comparison']['serial'],
                   questionHash=hashobj(q),firstHash=panel['firstHash'])
        _check_text(panel['first'],panel['firstHash'])
        _check_text(record['answer'],panel['answerHash'])
        expected=_build(rows,digest,q,r,panel['first'],panel['firstHash'],record['answer'],panel['answerHash'],who)
        require(hashobj(record)==hashobj(expected),'听审记录、题目、身份或状态已改变')
        require(panel['independent'] is True and not panel['reasons'],'非独立答卷，只可留作知情复核或缺听记录')
        require(not {_name(listener),_name(who['session'])} & {_name(m) for m in participants},
                '听者代号或会话与当前制作成员重合')
        return panel
    except (KeyError,IndexError,TypeError,AttributeError,OverflowError) as exc:
        raise ValueError('听审记录不完整，无法核查独立性') from exc
