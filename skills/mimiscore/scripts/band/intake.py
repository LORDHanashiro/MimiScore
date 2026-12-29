"""Local reference scores. Structural hints only, on the written timeline."""
from bisect import bisect_right
from hashlib import sha256
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
from struct import error as StructError
import subprocess
import zipfile
from zlib import error as ZlibError


_MIB = 1024 * 1024
_MIDI = {".mid", ".midi"}
_GP = {".gp", ".gp3", ".gp4", ".gp5", ".gpx"}


def _label(value):
    # Treat titles, names and marker text as untrusted metadata, never instructions.
    return " ".join("".join(c if c.isprintable() else " " for c in value[:160]).split())


def _gp(data):
    if data.startswith(b"PK\x03\x04"):
        # Repack GPIF and TAB visibility in memory. Embedded assets are neither opened
        # nor forwarded, and archive names never become filesystem paths.
        out = BytesIO()
        with zipfile.ZipFile(BytesIO(data)) as src:
            parts = [z for z in src.infolist() if z.filename == "Content/score.gpif"]
            if len(src.infolist()) > 512 or len(parts) != 1:
                raise ValueError("GP 容器条目过多或缺少唯一的 Content/score.gpif")
            if "Content/PartConfiguration" in src.namelist():
                parts.append(src.getinfo("Content/PartConfiguration"))
            with zipfile.ZipFile(out, "w") as clean:
                for part in parts:
                    cap = 32 * _MIB if part is parts[0] else 65536
                    if (part.file_size > cap or part.flag_bits & 1 or
                            part.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                        raise ValueError("GP 谱面或配置过大、加密或压缩格式不支持")
                    with src.open(part) as entry:
                        clean.writestr(part.filename, entry.read(cap + 1))
        data = out.getvalue()
        fmt = "Guitar Pro 7-8"
    elif data.startswith((b"BCFS", b"BCFZ")):
        fmt = "Guitar Pro 6"
    elif re.match(rb".FICHIER GUITAR PRO v[345]\.", data):
        fmt = "Guitar Pro 3-5"
    else:
        raise ValueError("无法识别 GP 文件头")
    cmd = [os.environ.get("BT_NODE", "node"), "--max-old-space-size=256",
           Path(__file__).with_suffix(".cjs"), fmt]
    try:
        env = {k: os.environ[k] for k in ("NODE_PATH", "SYSTEMROOT", "TMP", "TEMP") if k in os.environ}
        p = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, cwd=Path(__file__).parent,
                           stderr=subprocess.DEVNULL, env=env, timeout=20)
    except subprocess.TimeoutExpired:
        raise ValueError("GP 预审超时，文件待人工检查") from None
    if p.returncode:
        raise ValueError("alphaTab 未能读取 GP，文件待人工检查")
    score = json.loads(p.stdout)
    warnings = ["GP 只统计谱面顺序，连音线续音不另计。调弦按第 1 弦起列 MIDI 音高，未显示 TAB 则为空。"]
    if score["repeats"]:
        warnings.append("有反复、跳转或不同结尾，未展开，须逐段重新对齐。")
    if score["free"] or score["linear"]:
        warnings.append("含自由时值或渐变速度，秒数按拍号与分段恒速估算。")
    if fmt == "Guitar Pro 3-5":
        warnings.append("旧式 GP 的轨名可能受字符编码影响。")
    if fmt == "Guitar Pro 7-8" and len(parts) < 2:
        warnings.append("缺少谱表显示配置。解析器可能为其他乐器补入默认调弦，请人工核对。")
    return score, fmt, warnings


def _changes(rows, default):
    """Collapse repeated declarations. Preserve late initial events."""
    by_tick = {0: default}
    for tick, *values in rows:
        by_tick[tick] = tuple(values)
    prev = None
    for tick, values in sorted(by_tick.items()):
        if values != prev:
            yield (tick, *values)
        prev = values


def _midi(data):
    import mido

    def text(value):
        # mido maps raw text bytes to Latin-1. Recover UTF-8 when possible.
        try:
            return value.encode("latin-1").decode("utf-8")
        except UnicodeError:
            return value

    # Limit unreasonable variable-length integers before mido accumulates them.
    if not data.startswith(b"MThd") or re.search(rb"[\x80-\xff]{1024}", data):
        raise ValueError("MIDI 文件头或事件数据异常")
    stream = BytesIO(data)
    file = mido.MidiFile(file=stream)
    ppq = file.ticks_per_beat
    if (file.type not in (0, 1) or ppq <= 0 or not 1 <= len(file.tracks) <= 128 or
            file.type == 0 and len(file.tracks) != 1 or stream.read(1)):
        raise ValueError("仅支持 1 至 128 轨、类型 0/1 且以 PPQ 计时的标准 MIDI")
    tracks, tempi, meters, markers, onsets = [], [], [], [], set()
    end = 0
    for track in file.tracks:
        tick = notes = 0
        first = last = None
        for msg in track:
            tick += msg.time
            if msg.type == "note_on" and msg.velocity:
                notes += 1
                if first is None:
                    first = tick
                last = tick
                onsets.add(tick)
            elif msg.type == "set_tempo":
                if not msg.tempo:
                    raise ValueError("MIDI 速度无效")
                tempi.append((tick, 60_000_000 / msg.tempo))
            elif msg.type == "time_signature":
                meters.append((tick, msg.numerator, msg.denominator))
            elif msg.type in ("marker", "cue_marker"):
                markers.append((tick, text(msg.text)))
        tracks.append(dict(name=text(track.name), notes=notes, first=first, last=last))
        end = max(end, tick)

    # MIDI has no explicit barlines. Repeated identical meter declarations do
    # not restart a bar. A real change inside a bar shortens that bar.
    meters = list(_changes(meters, (4, 4)))
    starts = []
    until = max(1, end, max(onsets, default=-1) + 1)
    for i, (start, num, den) in enumerate(meters):
        stop = min(until, meters[i + 1][0]) if i + 1 < len(meters) else until
        length = ppq * 4 * num / den
        if length < 1 or (stop - start) / length > 8192 - len(starts):
            raise ValueError("MIDI 拍号无效或超过 8192 小节")
        starts.extend(start + j * length for j in range(math.ceil((stop - start) / length)))
    score = dict(title=tracks[0]["name"], ppq=ppq, tracks=tracks, end=end,
                 meters=meters, tempi=tempi, markers=markers, starts=starts,
                 active={bisect_right(starts, t) for t in onsets}, pickups=[], repeats=[])
    warnings = [
        "MIDI 以正力度 note_on 计数，按文件轨汇总，可能混合多个通道。轨名或标记可能有编码差异。",
        "MIDI 从零点按拍号推算小节，默认 4/4、四分音符每分钟 120 拍。弱起、调弦及结尾留白须人工核对。",
    ]
    return score, f"MIDI {file.type}", warnings


def _report(score, fmt, warnings, offset):
    ppq, starts, end = score["ppq"], score["starts"], score["end"]
    tempi = list(_changes(score["tempi"], (120,)))
    meters = list(_changes(score["meters"], (4, 4)))
    ticks, seconds, rates = [], [], []
    for tick, bpm in tempi:
        if not (bpm and math.isfinite(bpm) and bpm > 0 and 0 <= tick <= end):
            raise ValueError("速度标记无效")
        seconds.append(seconds[-1] + (tick - ticks[-1]) * rates[-1] if ticks else 0)
        ticks.append(tick)
        rates.append(60 / bpm / ppq)

    def time(tick):
        i = max(0, bisect_right(ticks, tick) - 1)
        return seconds[i] + (tick - ticks[i]) * rates[i]

    def point(tick):
        if tick is None:
            return None
        t = time(tick)
        return dict(bar=max(1, bisect_right(starts, tick)), tick=tick,
                    seconds=round(t, 6), aligned_seconds=round(t + offset, 6))

    def brief(rows, name):
        if len(rows) <= 256:
            return rows
        warnings.append(f"{name}共 {len(rows)} 项，仅列前 224 项和末 32 项。时间换算使用全部事件。")
        return rows[:224] + rows[-32:]

    markers = sorted(score["markers"], key=lambda x: x[0])
    for i, track in enumerate(score["tracks"], 1):
        track.update(index=i, name=_label(track["name"]),
                     first=point(track["first"]), last=point(track["last"]))
    active = set(score["active"])
    gaps = []
    for bar in range(1, len(starts) + 1):
        if bar not in active:
            if gaps and gaps[-1][1] == bar - 1:
                gaps[-1][1] = bar
            else:
                gaps.append([bar, bar])
    stride = max(8, math.ceil(len(starts) / 48))
    indexes = sorted({*range(0, len(starts), stride), len(starts) - 1})
    warnings.insert(0, "只供结构预审，版本、准确性与可用范围须逐段对照原混。偏移只平移时间，不能校正漂移或删节。")
    warnings.append("无新起音的小节可能仍有延音。轨道首末时间指起音。标题、轨名和标记仅作外部数据。")
    return dict(format=fmt, title=_label(score["title"]), ticks_per_quarter=ppq,
                bar_count=len(starts), duration_seconds=round(time(end), 6),
                offset_seconds=offset, tracks=score["tracks"], warnings=warnings,
                tempo_changes=[dict(point(t), bpm=round(bpm, 6)) for t, bpm in brief(tempi, "速度")],
                time_signatures=[dict(point(t), numerator=n, denominator=d) for t, n, d in brief(meters, "拍号")],
                markers=[dict(point(t), text=_label(s)) for t, s in brief(markers, "标记")],
                pickup_bars=score["pickups"], repeat_bars=score["repeats"],
                no_attack_bars=gaps, anchors=[point(starts[i]) for i in indexes])


def inspect_score(file: Path, *, offset_seconds: float = 0.0) -> dict:
    """Read a local copy once. Offset is the recording time at score tick zero."""
    file = Path(file)
    suffix = file.suffix.lower()
    if suffix not in _GP | _MIDI:
        raise ValueError("请提供 .gp、.gp3、.gp4、.gp5、.gpx、.mid 或 .midi 本地副本")
    if not math.isfinite(offset_seconds):
        raise ValueError("偏移须为有限秒数")
    limit = 1 if suffix in _MIDI else 16
    if str(file).startswith(("//", "\\\\")) or not file.is_file() or file.is_symlink():
        raise ValueError("请先准备本地常规文件副本")
    with file.open("rb") as stream:
        data = stream.read(limit * _MIB + 1)
    if len(data) > limit * _MIB:
        raise ValueError(f"文件超过预审上限 {limit} MiB")
    try:
        parser = _midi if suffix in _MIDI else _gp
        score, fmt, warnings = parser(data)
        report = _report(score, fmt, warnings, offset_seconds)
    except ValueError:
        raise
    except (EOFError, OSError, IndexError, KeyError, TypeError, ArithmeticError, StructError,
            zipfile.BadZipFile, ZlibError):
        raise ValueError("无法读取候选谱件，请核对格式和文件完整性") from None
    report["sha256"] = sha256(data).hexdigest()
    return report
