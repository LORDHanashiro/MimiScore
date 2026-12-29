"""Check listening notes against bt/1 actions. Never infer a part from a track label."""
from pathlib import Path
from .model import Clock, hashobj, number, pending_action, require, sha, validate


_FAMILIES = {'piano': range(6), 'strings': (40, 41, 42, 43, 44, 45, 48, 49, 50, 51)}
_KINDS = ('keys', 'voice', 'drums', 'guitar', 'bass')
_MARKS = ('palmMute', 'dead', 'staccato')


def _name(value):
    return isinstance(value, str) and value.strip() == value and bool(value)


def _read_row(row, duration):
    for field in ('observation', 'alternative'):
        require(isinstance(row.get(field), str) and row[field].strip(), '缺少 ' + field)
    span = row.get('span')
    require(isinstance(span, list) and len(span) == 2 and all(number(s) for s in span)
            and 0 <= span[0] < span[1] <= duration, '原录区间无效')
    route, role = row.get('route'), row.get('role')
    require(route in ('written', 'reduced', 'open', 'missing', 'rejected'), '去向无效')
    require(role in (*_KINDS, *_FAMILIES, 'other') or
            (role == 'unknown' and route in ('open', 'rejected')), '声部类别无效')
    if route != 'written':
        require(isinstance(row.get('reason'), str) and row['reason'].strip(), '缺少处理依据 reason')
    if role == 'other' or 'program' in row:
        require(type(row.get('program')) is int and 0 <= row['program'] <= 127, '缺少或无效的 program')
    if 'technique' in row or (role in ('guitar', 'bass') and route == 'written'):
        require(role in ('guitar', 'bass') and row.get('technique') in (*_MARKS, 'plain'), '技法未指定或无效')
    ids, part = row.get('ids', []), row.get('part')
    require(isinstance(ids, list) and all(isinstance(s, str) and s.strip() for s in ids)
            and len(set(ids)) == len(ids), '动作 ID 列表无效或重复')
    require((ids and _name(part) and route not in ('missing', 'rejected')) or
            (not ids and part is None and route not in ('written', 'reduced')), '去向与轨号、动作 ID 不符')
    return dict(id=row['id'], span=span, route=route, role=role, part=part, ids=ids,
                technique=row.get('technique'), observed=[], pending=[])


def inspect_layers(recording: Path, doc: dict, ledger: dict) -> dict:
    """Audit only the supplied discoveries. An open question can have no score action."""
    import soundfile as sf
    errors = []
    master = validate(doc, mark_errors=errors)['sha']
    digest, duration = sha(recording), sf.info(recording).duration
    clock = Clock(doc)
    tracks = {tr['id']: tr for tr in doc['tracks']}
    events = {e['id']: e for e in doc['events']}
    owners, parts, claimed, keyboards = {}, {}, {}, {}
    unresolved, results, losses = set(), [], []
    rows = ledger.get('layers') if isinstance(ledger, dict) else None
    if not isinstance(rows, list) or not rows:
        errors.append('至少登记一个原录发现或未决问题')
        rows = []
    elif ledger.get('recording') != digest or ledger.get('master', master) != master:
        errors.append('原录或指定母稿指纹不符')
        rows = []
    for index, row in enumerate(rows, 1):
        key = row.get('id') if isinstance(row, dict) else None
        if not _name(key):
            errors.append(f'第 {index} 行缺有效层 ID')
            continue
        limits = set()
        try:
            require(key not in owners, '层 ID 重复')
            require(_name(row.get('owner')), '缺有效负责人')
            owners[key] = row['owner']
            result = _read_row(row, duration)
            results.append(result)
            route, part, role = result['route'], result['part'], result['role']
            if route in ('open', 'missing', 'reduced'):
                unresolved.add(key)
            if not part:
                continue
            parts[key] = part
            require(part in tracks, '未知去向轨 ' + part)
            tr = tracks[part]
            kind, program = tr['kind'], tr['program']
            result.update(player=tr.get('player', part), kind=kind, program=program)
            if route == 'reduced':
                limits.add(('players', '乐手缩编，须保留独立原层并另核取舍'))
            if kind == 'keys':
                require(isinstance(result['player'], str) and result['player'].strip(), '无效键盘乐手')
                keyboards.setdefault(result['player'], set()).add(part)
                limits.add(('WAV', '内部键盘共用合成音色，不能核实钢琴和弦乐音色区别'))
            if route == 'written':
                require(kind == (role if role in _KINDS else 'keys'), '声部与去向轨类型不符')
                require(program in _FAMILIES.get(role, range(128)) and row.get('program', program) == program,
                        f'{role} 与轨道音色 program {program} 不符')
            a, b = result['span']
            for ident in result['ids']:
                require(ident in events, '动作不存在 ' + ident)
                e = events[ident]
                require(e['track'] == part, ident + ' 去向轨不符')
                require(a <= clock.sec(e['t']) < b, ident + ' 起点不在原录区间')
                if route == 'written':
                    if ident in claimed:
                        unresolved.add(claimed[ident])
                        raise ValueError(f"{ident} 已被 {claimed[ident]} 认领，核对叠录或缩编")
                    claimed[ident] = key
                flags = [k for k in _MARKS if e.get(k)]
                actual = flags[0] if flags else 'plain'
                result['observed'].append(dict(id=ident, position=clock.pos(e['t']), flags=flags,
                    pitch=None if e.get('dead') else e['n'], d=e['d'], gate=e['gate'],
                    **{k: e[k] for k in ('hand', 'string', 'fret') if k in e}))
                if pending_action(e):
                    result['pending'].append(ident)
                    unresolved.add(key)
                if e.get('dead'):
                    limits.add(('MIDI', '闷击保留指板占位音高，不能作和声依据'))
                elif e.get('palmMute'):
                    limits.add(('MIDI', '未传递掌闷控制'))
                if e.get('staccato'):
                    limits.add(('MIDI', '断奏仅按收音时值试听，特殊组合须另核'))
                if route == 'written' and result['technique']:
                    require(actual == result['technique'], f"{ident} 技法为 {actual}，与 {result['technique']} 不符")
        except ValueError as exc:
            errors.append(f'{key} {exc}')
            unresolved.add(key)
        losses.extend(dict(layer=key, carrier=c, detail=d) for c, d in sorted(limits))
    return dict(schema='bt-layers/1', recording=digest, master=master, ok=not errors,
                ledger=hashobj(ledger) if not errors else None, owners=owners, parts=parts, layers=results,
                unresolved=sorted(unresolved), errors=errors, losses=losses,
                sharedKeys={p: sorted(ids) for p, ids in keyboards.items() if len(ids) > 1},
                carriers={c: 'untested' for c in ('GP', 'MusicXML', 'PDF', 'WAV', 'MIDI')},
                scope='仅核已登记的原录位置与母稿动作。未判听、未核导出文件、未验收。')
