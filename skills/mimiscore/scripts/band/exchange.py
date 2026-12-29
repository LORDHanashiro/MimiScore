"""Private part proposals. Only a director reads across folders, never edits a score."""
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re
import stat

from .model import hashobj, require, sha


def _text(value):
    return isinstance(value, str) and value and value.strip() == value


def _digest(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value)


def _id(value):
    return _text(value) and re.fullmatch(r'[\w-]+', value) and not PureWindowsPath(value).is_reserved()


def _ref(value):
    return (isinstance(value, dict) and set(value) == {'rev', 'recordHash'}
            and type(value['rev']) is int and value['rev'] > 0 and _digest(value['recordHash']))


def _local(root, value):
    # Stored strings must be relative. CLI arguments can be absolute Path objects.
    require(isinstance(value, Path) or (_text(value) and not PureWindowsPath(value).anchor),
            f'需工作区相对路径 {value!r}')
    p = Path(str(value).replace('\\', '/'))
    relative = (root/p).relative_to(root)
    require(relative.parts and relative.parts[0].casefold() != '.bt', f'禁用路径 {value}')
    current = root
    for part in relative.parts:
        require(part.rstrip('. ') == part and not re.search(r'[:<>"/\\|?*\x00-\x1f]', part)
                and not PureWindowsPath(part).is_reserved(), f'路径无效 {value}')
        current /= part
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(info.st_mode) and not
                getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                f'禁用链接 {value}')
        require(stat.S_ISDIR(info.st_mode) or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
                f'须为私有普通文件或目录 {value}')
    require(current.resolve() == current, f'路径重定向 {value}')
    return current


def _layout(root, m):
    require(isinstance(m, dict) and _id(m.get('run')), 'manifest.run 无效')
    require(_digest(m.get('recording')), 'manifest.recording 须为原录 SHA-256')
    owners = m.get('owners')
    require(isinstance(owners, dict) and owners and all(_id(t) and _text(a) for t,a in owners.items())
            and len({t.casefold() for t in owners}) == len(owners), 'manifest.owners 任务或作者无效')
    folders = m.get('folders', {})
    require(isinstance(folders, dict) and folders.keys() <= owners.keys(), 'manifest.folders 未知任务')
    result = {}
    for t in owners:
        path = _local(root, folders.get(t, f"exchange/{m['run']}/{t}"))
        for task, other in result.items():
            a, b = path.as_posix().casefold()+'/', other.as_posix().casefold()+'/'
            require(not a.startswith(b) and not b.startswith(a), f'任务目录重叠 {task} {t}')
        result[t] = path
    return result


def ensure_report_path(root, manifest, out):
    root = root.resolve()
    p = _local(root, out)
    # A broken manifest must still be diagnosable outside the exchange.
    try:
        private = list(_layout(root, manifest).values())
    except (ValueError, OSError, RuntimeError):
        private = [root/'exchange']
        folders = manifest.get('folders') if isinstance(manifest, dict) else None
        if isinstance(folders, dict):
            for name in folders.values():
                try:
                    private.append(_local(root, name))
                except (ValueError, OSError, RuntimeError):
                    continue
    for folder in private:
        require(not p.is_relative_to(folder) and not folder.is_relative_to(p),
                f'报告不得写入任务目录 {folder.relative_to(root)}')
    return p


def _validate(spec):
    require(isinstance(spec, dict), '递交单须为对象')
    unknown = set(spec) - {'run','recording','task','author','rev','next','dissent','previous','inputs','replaces'}
    require(not unknown, f'未知字段 {sorted(unknown)}')
    for k in ('run','task'):
        require(_id(spec.get(k)), k+' 需任务代号')
    for k in ('author','next'):
        require(_text(spec.get(k)), k+' 不能为空')
    require(_digest(spec.get('recording')), 'recording 须为原录 SHA-256')
    rev = spec.get('rev')
    require(type(rev) is int and rev >= 1, 'rev 须为正整数')
    require(spec.get('previous') is None if rev == 1 else _digest(spec.get('previous')),
            'previous 须指向紧前一单的 recordHash，初版留空')
    dissent = spec.get('dissent', [])
    require(isinstance(dissent, list) and all(map(_text, dissent)) and len(set(dissent)) == len(dissent),
            'dissent 须为不重复的异议编号数组')
    inputs = spec.get('inputs', {})
    require(isinstance(inputs, dict), 'inputs 须为任务到版本的映射')
    for task, ref in inputs.items():
        require(_id(task) and task != spec['task'] and _ref(ref),
                f'inputs.{task} 需其他任务的 rev 与 recordHash')
    replaces = spec.get('replaces', {})
    require(isinstance(replaces, dict) and all(_text(k) and _digest(v) for k,v in replaces.items()),
            'replaces 需退件路径与字节 SHA-256')


def _encode(record):
    return (json.dumps(record, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=1)+'\n').encode('utf8')


def _payload(root, folder, value):
    p = _local(root, value)
    require(p.parent == folder/'data', f'payload 必须在本任务 data 目录 {value}')
    require(p.is_file() and p.stat().st_size, f'payload 缺失或为空 {value}')
    return p


def submit(root: Path, spec: dict, payload: Path, out: Path):
    """The author only needs their own directory and assigned input references."""
    root = root.resolve()
    _validate(spec)
    p = _local(root, out)
    require(p.suffix == '.json' and p.parent != root, '须在任务目录内另建 .json 单')
    data = _payload(root, p.parent, payload)
    for name, digest in spec.get('replaces', {}).items():
        bad = _local(root, name)
        require(bad.parent == p.parent and bad.suffix == '.json' and bad != p and sha(bad) == digest,
                f'退件路径或字节指纹不符 {name}')
    record = dict(schema='bt-submission/1', inputs={}, dissent=[], replaces={}, previous=None)
    record.update(spec, payload=data.relative_to(root).as_posix(), payloadHash=sha(data))
    record['recordHash'] = hashobj(record)
    raw = _encode(record)
    with p.open('xb') as f:
        f.write(raw)
    return record


def _read(root, p, record, m, task):
    require(isinstance(record, dict) and record.get('schema') == 'bt-submission/1', 'schema 错误')
    spec = record.copy()
    digest = spec.pop('recordHash', None)
    require(_digest(digest) and hashobj(spec) == digest, 'recordHash 不符')
    spec.pop('schema')
    payload = spec.pop('payload', None)
    expected = spec.pop('payloadHash', None)
    missing = {'previous','inputs','dissent','replaces'} - spec.keys()
    require(not missing, f'单据缺字段 {sorted(missing)}')
    _validate(spec)
    for key, wanted in dict(run=m['run'], recording=m['recording'], task=task, author=m['owners'][task]).items():
        require(spec[key] == wanted, f'{key} 不符，应为 {wanted}，收到 {spec[key]}')
    data = _payload(root, p.parent, payload)
    actual = sha(data)
    require(actual == expected, f'payloadHash 不符 {payload}，实测 {actual}')


def _check_versions(m, heads, versions, errors):
    """Check pinned history separately from freshness of the selected parts."""
    for key in ('requires','pins'):
        values = m.get(key, {})
        require(isinstance(values, dict) and values.keys() <= versions.keys(), f'manifest.{key} 未知任务')
    for task, records in versions.items():
        prior = None
        for rev, record in sorted(records.items()):
            where = f"{task} rev{rev} {record['file']}"
            if rev != (prior['rev']+1 if prior else 1):
                errors.append(f'{where} 缺前序版本')
            elif prior and record['previous'] != prior['recordHash']:
                errors.append(f"{where} previous 不符，须为 {prior['recordHash']}")
            inputs = record['inputs']
            if prior:
                missing = prior['inputs'].keys() - inputs.keys()
                if missing:
                    errors.append(f'{where} 漏掉依赖 {sorted(missing)}')
            for source, ref in inputs.items():
                peer = versions.get(source, {}).get(ref['rev'])
                label = f"{where} inputs.{source} rev{ref['rev']}"
                if not peer or peer['recordHash'] != ref['recordHash']:
                    errors.append(label+' 缺版本或 recordHash 不符')
                elif record is heads[task] and peer is not heads[source]:
                    current = heads[source]
                    errors.append(f"{label} 已过期，复核 rev{current['rev']} {current['recordHash']}")
            prior = record
        if task in m.get('requires', {}) and task in heads:
            wanted = m['requires'][task]
            require(isinstance(wanted, list) and all(map(_id, wanted)) and len(set(wanted)) == len(wanted),
                    f'manifest.requires.{task} 需不重复的依赖任务数组')
            if set(wanted) != set(heads[task]['inputs']):
                errors.append(f"{heads[task]['file']} inputs 应为 {wanted}，收到 {sorted(heads[task]['inputs'])}")
        if task in m.get('pins', {}):
            pin = m['pins'][task]
            require(_ref(pin), f'manifest.pins.{task} 需 rev 与 recordHash')
            if records.get(pin['rev'], {}).get('recordHash') != pin['recordHash']:
                errors.append(f"pins.{task} 已存档 rev{pin['rev']} 丢失或被替换")


def _collect(root, m, report, dissent):
    folders = _layout(root, m)
    report.update(run=m['run'], recording=m['recording'], owners=m['owners'])
    returns = m.get('returns', {})
    require(isinstance(returns, dict), 'manifest.returns 需退件映射')
    errors = report['errors']
    versions = {t:{} for t in folders}
    rejected = {}
    returned_revs = {}
    for task, folder in folders.items():
        records = versions[task]
        try:
            entries = sorted(folder.iterdir())
        except OSError as e:
            errors.append(f'{task} {folder.relative_to(root)} {e}')
            continue
        for p in entries:
            name = p.relative_to(root).as_posix()
            try:
                _local(root, p)
                if p.name == 'data' and p.is_dir():
                    continue
                require(p.suffix == '.json' and p.is_file(), '任务目录只放 .json 递交单及 data 子目录')
                raw = p.read_bytes()
                digest = hashlib.sha256(raw).hexdigest()
                report['received'][name] = dict(sha256=digest)
                if name in returns:
                    request = returns[name]
                    require(isinstance(request, dict) and request.get('sha256') == digest
                            and _text(request.get('reason')) and _digest(request.get('repair')),
                            '退件需实测 sha256、修复单 repair 和原因 reason')
                    rejected[name] = request
                try:
                    record = json.loads(raw)
                except (ValueError, RecursionError):
                    if name in rejected:
                        continue
                    raise
                if isinstance(record, dict) and isinstance(record.get('dissent'), list):
                    dissent.update(k for k in record['dissent'] if _text(k))
                if name in rejected:
                    # A readable local revision keeps its slot even when its payload is damaged.
                    # A truncated file or a different round cannot establish a local revision.
                    if (isinstance(record, dict) and record.get('task') == task
                            and record.get('run') == m['run'] and record.get('recording') == m['recording']
                            and type(record.get('rev')) is int and record['rev'] > 0):
                        returned_revs[name] = record['rev']
                    continue
                require(raw == _encode(record), '递交单字节格式改变')
                _read(root, p, record, m, task)
                rev = record['rev']
                report['received'][name].update({k:record[k] for k in (
                    'task','author','rev','recordHash','payload','payloadHash','dissent','next')})
                if rev in records:
                    errors.append(f"{task} rev{rev} 同号冲突 {records[rev]['file']} 与 {name}")
                else:
                    records[rev] = dict(record, file=name, sha256=digest)
            except (ValueError, OSError, RuntimeError) as e:
                errors.append(f'{task} {name} {e}')
        if not records:
            errors.append(f'{task} {folder.relative_to(root)} 缺合格递交单')
    repairs = {}
    for task, records in versions.items():
        for record in records.values():
            for name, digest in record['replaces'].items():
                request = rejected.get(name, {})
                if (name in repairs or request.get('sha256') != digest
                        or request.get('repair') != record['recordHash']
                        or (root/name).parent != folders[task]):
                    errors.append(f"{record['file']} 退件 {name} 未与本任务 returns 双向绑定")
                else:
                    repairs[name] = record['file']
                    if name in returned_revs and returned_revs[name] != record['rev']:
                        errors.append(f"{record['file']} rev{record['rev']} 不能替换 {name} rev{returned_revs[name]}，须同版修复")
    for name in returns.keys() - repairs.keys():
        errors.append(f'{name} 缺退件原文件或对应修复单')
    report['returns'] = rejected
    heads = {t:rs[max(rs)] for t,rs in versions.items() if rs}
    _check_versions(m, heads, versions, errors)
    if not errors:
        report['selected'] = heads


def review(root: Path, manifest: dict):
    """A failed review offers locations for repair but never selects an older part."""
    report = dict(schema='bt-exchange/1', run=None, recording=None, owners={}, ok=False,
                  selected={}, unresolved=[], errors=[], received={}, returns={})
    dissent = set()
    try:
        _collect(root.resolve(), manifest, report, dissent)
    except (ValueError, OSError, RuntimeError) as e:
        report['errors'].append(str(e))
    report['unresolved'] = sorted(dissent)
    report['ok'] = not report['errors']
    return report
