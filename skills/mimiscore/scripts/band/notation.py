"""MimiScore print pipeline. Only data in the supplied bt/1 document is scored."""
from bisect import bisect_right
from collections import Counter, defaultdict
from itertools import accumulate
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED
import hashlib
import json
import os
import re
import subprocess

from .notation_xml import STRINGS, is_pickup, starts_of, technique, verify_xml, write_xml

MM = 72 / 25.4


def layout_settings(doc):
    """Parse per-score print requests. Bar numbers follow the printed pickup."""
    data = doc.get("layout", {})
    names = {"full"} | {tr["id"] for tr in doc["tracks"]}
    if not isinstance(data, dict) or not set(data) <= names:
        raise ValueError("layout 须以 full 或现有轨道 id 为键")
    first = int(not is_pickup(doc))
    boundaries = range(first, first + len(doc["bars"])-1)
    lists = {"pageAfter", "lineAfter", "avoidTurnAfter", "spreadAfter"}
    limits = {"staffMm": (4, 8), "measureSpacing": (.75, 3),
              "minTurnSeconds": (0, 60), "minTabGapMm": (0, 10)}
    for name, opt in data.items():
        if not isinstance(opt, dict) or set(opt) - lists - limits.keys():
            raise ValueError(f"layout.{name} · 未知或不合法的制版选项")
        for key, value in opt.items():
            if key in lists:
                valid = (isinstance(value, list) and
                         all(type(n) is int and n in boundaries for n in value) and
                         len(set(value)) == len(value))
            else:
                lo, hi = limits[key]
                valid = type(value) in (float, int) and lo <= value <= hi
            if not valid:
                raise ValueError(f"layout.{name}.{key} · 重复、越界或类型错误")
        if set(opt.get("avoidTurnAfter", ())) & _forced_pages(opt):
            raise ValueError(f"layout.{name} · 指定的换页与避翻位置冲突")
    return data


def _forced_pages(opt):
    return set(opt.get("pageAfter", ())) | set(opt.get("spreadAfter", ()))


def _breaks(doc, tr, opt):
    first = int(not is_pickup(doc))
    cuts = dict(_pickup_breaks(doc, tr))
    cuts.update((n-first, "line") for n in opt.get("lineAfter", ()))
    cuts.update((n-first, "page") for n in _forced_pages(opt))
    return cuts


def _convert(exe, tmp, jobs):
    batch = tmp / "convert.json"
    batch.write_text(json.dumps([{"in": src.as_posix(), "out": [o.as_posix() for o in outputs]}
                                 for src, outputs in jobs], ensure_ascii=False), encoding="utf-8")
    env = dict(os.environ, TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp))
    kwargs = {}
    if os.name == "nt":
        for key in ("APPDATA", "LOCALAPPDATA"):
            (tmp / key).mkdir(exist_ok=True)
            env[key] = str(tmp / key)
        env["QT_QPA_PLATFORM"] = "windows"
        info = subprocess.STARTUPINFO()
        info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        info.wShowWindow = subprocess.SW_HIDE
        kwargs.update(startupinfo=info, creationflags=subprocess.CREATE_NO_WINDOW)
    res = subprocess.run([exe, "-j", str(batch)], cwd=tmp, env=env, capture_output=True, timeout=900, **kwargs)
    missing = [p.name for _, outputs in jobs for p in outputs if not p.is_file() or not p.stat().st_size]
    if res.returncode or missing:
        raise RuntimeError(f"MuseScore 转换状态 {res.returncode}，缺少 {missing}。请检查 4.x 版本和系统字体。")


def _set(node, key, value):
    el = node.find(key)
    if el is None:
        el = ET.SubElement(node, key)
    el.text = str(value)


def _staff_lines(tr):
    if tr["kind"] in STRINGS:
        return [5, len(tr["tuning"])]
    return [5, 5] if tr["kind"] == "keys" else [5]


def _gesture_lines(text):
    """Keep long TAB directions anchored to the attack. Wrap at a turn."""
    rows = []
    while len(text) > 18:
        turns = [i for i, c in enumerate(text[:19]) if i and c in "–↑↓/"]
        if not turns:
            break
        cut = max((i for i in turns if text[i] in "–/"), default=turns[-1])
        rows.append(text[:cut])
        text = text[cut:]
    rows.append(text)
    return rows


def _print_source(doc, tracks, path, folder, stats):
    """Make dropped TAB techniques visible in the converter's import copy."""
    names = {t["id"] for t in tracks}
    wanted = {e["id"] for e in doc["events"] if e["track"] in names and e.get("legatoToNext")}
    gestures = {e["id"]: (bool(e.get("slide")), text) for e in doc["events"] if e["track"] in names
                and (text := technique(e, tab=True))}
    if not wanted and not stats["legato"] and not gestures:
        return path, []
    tree = ET.parse(path)
    starts = starts_of(doc)
    marks = []
    staff = 0
    for tr, part in zip(tracks, tree.findall("part"), strict=True):
        staff += len(_staff_lines(tr))
        if tr["kind"] not in STRINGS:
            continue
        for i, bar in enumerate(part.findall("measure")):
            # The source note can span ties. Use the actual marked fragment.
            grouped = defaultdict(list)
            string_counts = Counter()
            for note in bar.findall("note"):
                if note.findtext("staff") != "2" or note.find("pitch") is None:
                    continue
                token, _, tick = note.get("id").split("_")
                eid = bytes.fromhex(token[1:]).decode()
                tick = int(tick)
                string_counts[tick] += 1
                if eid in gestures:
                    tech = note.find("notations/technical")
                    # Avoid a second, reader-specific approximation of the curve.
                    for bend in tech.findall("bend"):
                        tech.remove(bend)
                    slide, label = gestures[eid]
                    tie = "start" if slide else "stop"
                    if note.find(f'notations/tied[@type="{tie}"]') is None:
                        grouped[tick, True].append((int(tech.findtext("string")), label, eid))
                for tech in note.findall('notations/technical/*[@type="start"]'):
                    if tech.tag not in ("hammer-on", "pull-off"):
                        continue
                    grouped[tick, False].append((int(tech.get("number")), tech.text, eid))
            for (tick, gesture), notes in sorted(grouped.items()):
                notes.sort()
                if len(notes) == 1 and not (gesture and string_counts[tick] > 1):
                    text = notes[0][1]
                elif gesture:
                    text = "/".join(f"S{n} {s}" for n, s, _ in notes)
                else:
                    text = "/".join(f"{s}{n}" for n, s, _ in notes)
                lines = _gesture_lines(text) if gesture else [text]
                direction = ET.Element("direction", placement="above")
                ET.SubElement(ET.SubElement(direction, "direction-type"), "words",
                              {"font-style": "italic", "font-size": "8"}).text = "\n".join(lines)
                _set(direction, "offset", tick-starts[i])
                _set(direction, "staff", 2)
                bar.insert(list(bar).index(bar.find("note")), direction)
                marks.append(dict(staff=staff, bar=i, tick=tick, text=text, lines=lines, gesture=gesture,
                                  ids=[eid for _, _, eid in notes]))
    found = [eid for m in marks if not m["gesture"] for eid in m["ids"]]
    if set(found) != wanted or len(found) != len(wanted) or len(found) != stats["legato"]:
        raise ValueError(f"{path.stem} · 击勾弦与母稿不符 {sorted(wanted ^ set(found))}")
    if Counter(eid for m in marks if m["gesture"] for eid in m["ids"]) != Counter(gestures.keys()):
        raise ValueError(f"{path.stem} · TAB 推弦或滑出与母稿不符")
    src = folder / "engrave.musicxml"
    tree.write(src, encoding="utf-8", xml_declaration=True)
    return src, marks


def _prepare(src, dest, stats, mm, full, breaks=(), spacing=None, marks=()):
    """Modify an ephemeral native print copy only. Keep TAB silent even in this copy."""
    with ZipFile(src) as inf, ZipFile(dest, "x", compression=ZIP_DEFLATED) as outf:
        for filename in inf.namelist():
            raw = inf.read(filename)
            if filename.endswith(".mscx"):
                root = ET.fromstring(raw)
                score = root.find("Score")
                if (len(score.findall(".//Note")) != stats["notes"] + stats["tab_cues"] or
                        len(score.findall('.//Note[play="0"]')) != stats["tab_cues"] or
                        len(score.findall(".//Lyrics")) != stats["lyrics"]):
                    raise ValueError(f"{src.stem} · 制版中间件的音符、TAB 静音或字头数不符")
                staves = score.findall("Staff")
                expected = Counter((m["staff"], m["bar"], m["text"]) for m in marks)
                actual = Counter()
                # Keep both barlines and the staff bracket, but leave the space
                # occupied by multiline techniques free of connecting strokes.
                definitions = score.findall("Part/Staff")
                for n in {m["staff"] for m in marks if len(m["lines"]) > 1}:
                    _set(definitions[n-2], "barLineSpan", 0)
                for st, music in zip(score.findall("Part/Staff/StaffType"), staves, strict=True):
                    if st.get("group") != "tablature":
                        continue
                    for i, bar in enumerate(music.findall("Measure")):
                        for text in bar.findall(".//StaffText/text"):
                            actual[int(music.get("id")), i, "".join(text.itertext())] += 1
                    _set(st, "stemless", 1)
                    _set(st, "showRests", 0)
                    _set(st, "lineDistance", 1.4)
                    for chord in music.findall(".//Chord"):
                        for small in chord.findall("small"):
                            chord.remove(small)
                        for n in chord.findall("Note"):
                            if n.findtext("play") != "0":
                                raise ValueError(f"{src.stem} · TAB 未静音")
                            # The top staff carries the actual ties. Only continuation
                            # frets receive parentheses, including ties inside a bar.
                            for tie in n.findall('Spanner[@type="Tie"]'):
                                if tie.find("prev") is not None:
                                    # In native TAB this is the renderer's parenthesized
                                    # fret switch. Cue playback remains explicitly off.
                                    _set(n, "ghost", 1)
                                n.remove(tie)
                if actual != expected:
                    missing = [m["ids"] for m in marks if (m["staff"], m["bar"], m["text"]) in expected-actual]
                    raise ValueError(f"{dest.stem} · TAB 奏法导入不符，缺失 {missing}，多出 {actual-expected}")
                first = staves[0]
                box = first.find("VBox")
                if box is None:
                    box = ET.Element("VBox")
                    first.insert(0, box)
                for child in box.findall("Text"):
                    box.remove(child)
                _set(box, "height", round(4 * 24 / mm, 3))
                bars = first.findall("Measure")
                for index, br in breaks:
                    lb = ET.SubElement(bars[index], "LayoutBreak")
                    _set(lb, "subtype", br)
                raw = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            elif filename == "score_style.mss":
                root = ET.fromstring(raw)
                style = root.find("Style")
                settings = dict(showHeader=0, showFooter=0, hideEmptyStaves=0, createMultiMeasureRests=0,
                                staffDistance=6.5, akkoladeDistance=5, maxAkkoladeDistance=6.5,
                                lastSystemFillLimit=0 if any(m["gesture"] for m in marks) else .5,
                                measureSpacing=spacing or (1.3 if full and mm > 5.5 else 1.5),
                                tabShowTiedFret=1, tabParenthesizeTiedFret=1, tabFretNumberFontSize=10,
                                minSystemDistance=9, spatium=mm / 4)
                if not full:
                    settings.update(firstSystemInstNameVisibility=2, subsSystemInstNameVisibility=2)
                for key, val in settings.items():
                    _set(style, key, val)
                raw = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            outf.writestr(filename, raw)


def _timing(doc, track):
    bars, q = doc["bars"], doc["ppq"]
    starts = starts_of(doc)
    seconds = list(accumulate((b["ticks"] * 60 / b["bpm"] / q for b in bars), initial=0.0))
    ev = sorted((e["t"], e["t"]+e["d"]) for e in doc["events"] if not track or e["track"] == track["id"])
    onsets = [x for x, _ in ev]
    ends = list(accumulate((y for _, y in ev), max, initial=0))

    def at(t):
        i = min(len(bars)-1, bisect_right(starts, t)-1)
        return seconds[i] + (t - starts[i]) * 60 / q / bars[i]["bpm"]

    def gap(index):
        tick = starts[index]
        k = bisect_right(onsets, tick-1)
        left = ends[k]
        right = onsets[k] if k < len(ev) else starts[-1]
        hold = left > tick
        before, after = 0.0, 0.0
        if not hold:
            before = at(tick) - at(left)
            after = at(right) - at(tick)
        return dict(before_s=round(before, 4), after_s=round(after, 4),
                    rest_s=round(before+after, 4), held=hold,
                    recording_s=round(at(tick)+doc["offset"], 5))

    return seconds, gap


def _measure_map(path, doc, times):
    score = ET.parse(path)
    elements = sorted(score.findall("elements/element"), key=lambda el: int(el.get("id")))
    if len(elements) != len(doc["bars"]):
        raise ValueError(f"{path.stem} · 输出小节数与母稿不同")
    pages = [int(el.get("page")) + 1 for el in elements]
    if pages != sorted(pages) or set(pages) != set(range(1, pages[-1]+1)):
        raise ValueError(f"{path.stem} · 输出页序异常")
    starts = [int(e.get("position")) for e in score.findall("events/event")]
    if len(starts) != len(elements):
        raise ValueError(f"{path.stem} · 输出小节定位缺失")
    drift = max(abs(pos - t * 1000) for pos, t in zip(starts, times))
    if drift > 3:
        raise ValueError(f"{path.stem} · 谱面与速度图最大偏差 {drift:.1f} 毫秒")
    return pages, elements, round(drift, 2)


def _systems(elements):
    rows = []
    for i, el in enumerate(elements):
        if not i or (el.get("page"), el.get("y")) != (elements[i-1].get("page"), elements[i-1].get("y")):
            rows.append(i)
    return rows + [len(elements)]


def _pickup_breaks(doc, tr):
    if tr is None or tr["kind"] != "voice":
        return []
    starts = starts_of(doc)
    attacks = sorted((e["t"], e["t"]+e["d"]) for e in doc["events"] if e["track"] == tr["id"])
    prev = 0
    breaks = []
    for k, (tick, stop) in enumerate(attacks[:-1]):
        i = bisect_right(starts, tick)-1
        if (i > 0 and prev <= starts[i] and
                tick - starts[i] >= doc["bars"][i]["ticks"] * .75 and
                starts[i+1] <= attacks[k+1][0] <= starts[i+1] + doc["ppq"]):
            breaks.append((i-1, "line"))
        prev = max(prev, stop)
    return breaks


def _orphan_breaks(rows, base):
    """Rebalance a lonely system at an ending or within a part."""
    trial = {}
    for a, b, c in zip(rows, rows[1:], rows[2:]):
        if c-b == 1 and b-a >= 3 and b-1 not in base:
            shift = min(2, (b-a-1)//2)
            trial[b-shift-1] = "line"
    return trial


def _balance(pages, elements, gap, doc, opt, pickup_ends, flexible=False, reserve=0.):
    """Try genuine rests at systems or at barlines within them, then remeasure."""
    rows = _systems(elements)
    slots = [i for i, bar in enumerate(rows[:-1]) if not i or pages[bar] != pages[bar-1]]
    slots.append(len(rows)-1)
    cuts = []
    if len(slots) < 3:
        return cuts
    room = max(y-x for x, y in zip(slots, slots[1:]))
    if room < 2:
        return cuts
    # Fractional systems are estimates. Score the actual rendered pages again.
    positions = [0.]
    for i, j in zip(rows, rows[1:]):
        widths = [max(1., float(e.get("sx"))) for e in elements[i:j]]
        total = sum(widths)
        positions.extend(positions[i] + w/total for w in accumulate(widths))
    first_room = slots[1]
    if flexible:
        rows = list(range(len(pages)+1))
    if reserve:
        # A page cut inside a system can consume part of one extra row.
        # Leave some space for that row and let the renderer judge the result.
        room -= reserve
        first_room = max(1, min(room, first_room - .25))
    avoid = {n + int(is_pickup(doc)) for n in opt.get("avoidTurnAfter", ())}
    forced = {n + int(is_pickup(doc)) for n in _forced_pages(opt)}
    best = {0: (0, None)}
    floor = 0
    for j in range(1, len(rows)):
        pos = rows[j]
        end = j == len(rows)-1
        rest = gap(pos) if not end else {}
        penalty = 0 if end else ((5 if rest["held"] else 4) if not rest["rest_s"]
                                 else 2 / (1+rest["rest_s"]))
        if pos in avoid:
            penalty += 100
        if pos in pickup_ends:
            penalty += 10
        if not end and rest["rest_s"] < opt.get("minTurnSeconds", .5):
            penalty += 2
        if not end and doc["bars"][pos].get("label"):
            penalty -= .15
        choices = []
        for i in range(j-1, floor-1, -1):
            used = positions[pos] - positions[rows[i]]
            if used > room + .001:
                break
            if not i and used > first_room + .001:
                continue
            cost = best[i][0]
            waste = (1 - used / room) ** 2
            orphan = 6 if pos-rows[i] == 1 else 0
            # A lone closing system wastes as much paper as an empty middle page.
            choices.append((cost + 1 + penalty + orphan + 3*waste, i))
        best[j] = min(choices)
        if pos in forced:
            floor = j
    j = best[len(rows)-1][1]
    while j:
        cuts.append((rows[j]-1, "page"))
        j = best[j][1]
    return cuts[::-1]


def _cost(pages, elements, gap, doc, opt, pickup_ends):
    # Penalize lost page-turn windows without treating any duration as guaranteed safe.
    first = int(not is_pickup(doc))
    cuts = {i-1+first for i in range(1, len(pages)) if pages[i] != pages[i-1]}
    points = [gap(b+1-first) for b in sorted(cuts - set(opt.get("spreadAfter", ())))]
    rows = _systems(elements)
    page_starts = [0] + sorted(b+1-first for b in cuts) + [len(pages)]
    return (len(_forced_pages(opt) - cuts), len(cuts.intersection(opt.get("avoidTurnAfter", ()))),
            len(set(rows[1:-1]).intersection(pickup_ends)),
            sum(g["rest_s"] == 0 for g in points), sum(g["held"] for g in points),
            sum(g["rest_s"] < opt.get("minTurnSeconds", .5) or not g["rest_s"] for g in points),
            sum(j-i == 1 for i, j in zip(page_starts, page_starts[1:])),
            pages.count(pages[-1]) == 1, len(points), rows[-1]-rows[-2] == 1,
            len([i for i in rows[:-1] if pages[i] == pages[-1]]) == 1,
            sum(j-i == 1 for i, j in zip(rows, rows[1:])),
            sum(1/(1+g["rest_s"]) for g in points))


def _positions(path):
    tree = ET.parse(path)
    records = {el.get("id"): el for el in tree.findall("elements/element")}
    return {int(ev.get("position")): records[ev.get("elid")] for ev in tree.findall("events/event")}


def _spacing(by_ms, doc, tr, times, pages):
    """Compare actual x-distances of the first and last attacks of repeating rhythms."""
    by_bar = defaultdict(set)
    starts = starts_of(doc)
    for e in doc["events"]:
        if tr is not None and e["track"] != tr["id"]:
            continue
        i = bisect_right(starts, e["t"])-1
        by_bar[i].add((e["t"]-starts[i], e["d"]))
    groups = defaultdict(list)
    numbered = int(not is_pickup(doc))
    for i, rhythm in sorted(by_bar.items()):
        ticks = sorted(set(t for t, duration in rhythm))
        if len(ticks) < 2:
            continue
        b = doc["bars"][i]
        xs = []
        for t in [ticks[0], ticks[-1]]:
            stamp = round(1000 * (times[i] + t * 60 / doc["ppq"] / b["bpm"]))
            el = next((by_ms[k] for k in (stamp, stamp-1, stamp+1) if k in by_ms), None)
            if el is not None and int(el.get("page"))+1 == pages[i]:
                xs.append(float(el.get("x")))
        if len(xs) == 2 and xs[0] < xs[1]:
            key = (b["num"], b["den"], tuple(sorted(rhythm)))
            groups[key].append((i+numbered, round((xs[1]-xs[0]) / 200 / MM, 2)))
    audit = []
    for entries in groups.values():
        if len(entries) < 2:
            continue
        low = min(entries, key=lambda x: x[1])
        high = max(entries, key=lambda x: (x[1], x[0]))
        audit.append(dict(n=len(entries), narrow_bar_mm=low, wide_bar_mm=high,
                          ratio=round(high[1]/max(.01,low[1]), 3)))
    return sorted(audit, key=lambda r: r["ratio"], reverse=True)


def _draw(page, text, font, x, y, size, anchor="left", limit=495):
    name = "BTHan" if not text.isascii() else "BTLatin"
    face = font[name]
    text = " ".join(text.split())
    size = min(size, limit / max(face.text_length(text, fontsize=1), 1))
    x -= face.text_length(text, fontsize=size) * {"left": 0, "right": 1, "center": .5}[anchor]
    page.insert_font(fontname=name, fontbuffer=face.buffer)
    page.insert_text((x, y), text, fontname=name, fontsize=size)


def _publish(src, dest, doc, tr, pages):
    import pymupdf as pdf
    font = {"BTHan": pdf.Font("china-s"), "BTLatin": pdf.Font("tiro")}
    with pdf.open(src) as d:
        if len(d) != pages[-1]:
            raise ValueError(f"{dest.name} · 乐谱页码与实页不符")
        for k, page in enumerate(d):
            if abs(page.rect.width / MM - 210) > .4 or abs(page.rect.height / MM - 297) > .4:
                raise ValueError(f"{dest.name} · 页面不是 A4")
            page.set_mediabox(pdf.Rect(0, 0, 210 * MM, 297 * MM))
            mid = page.rect.width / 2
            if k == 0:
                _draw(page, doc["title"], font, mid, 56, 22, "center")
                _draw(page, " · ".join(filter(None, [doc.get("artist"), doc["edition"]])),
                      font, 194*MM, 75, 10, "right", 360)
                _draw(page, "扒谱   " + doc["transcriber"], font, 194*MM, 90, 10, "right", 360)
                if tr:
                    _draw(page, tr["name"], font, 16*MM, 90, 12, limit=125)
            _draw(page, str(k+1), font, mid, 286*MM, 10, "center")
        toc = [[1, str(b["label"]), pages[k]] for k, b in enumerate(doc["bars"]) if b.get("label")]
        if not toc:
            toc = [[1, doc["title"], 1]]
        d.set_toc(toc)
        d.set_metadata(dict(title=doc["title"], author=doc["transcriber"], subject=doc["edition"]))
        d.subset_fonts()
        d.save(dest, garbage=4, deflate=True)


def _tab_gaps(page, minimum, drawings=None):
    """Probe MuseScore's paired cubic fret parentheses in page coordinates.

    Measure between the outer edges at mid-height, not the loose Bézier
    control boxes. Only compare two neighboring parentheses on the same string.
    """
    frets = []
    for span in page.get_texttrace():
        if span["font"] == "FreeSans" and all(48 <= c[0] <= 57 for c in span["chars"]):
            x, y, right, bottom = span["bbox"]
            frets.append((x, (y+bottom)/2, right))
    lines = defaultdict(list)
    for path in drawings if drawings is not None else page.get_drawings():
        items = path["items"]
        if path["type"] != "fs" or len(items) != 2 or any(c[0] != "c" for c in items):
            continue
        a, b, c, d = items[0][1:]
        if not (3 < d.y-a.y < 80 and abs(a.x-d.x) < .01 and
                abs(b.x-c.x) < .01 and .4 < abs(b.x-a.x) < 15):
            continue
        right = b.x > a.x
        # Chord continuations share tall parentheses. Reject a drum ghost-note
        # bracket in a full score unless an actual TAB digit is inside it.
        if not any(a.y <= y <= d.y and (0 <= a.x-r <= 3 if right else 0 <= l-a.x <= 3)
                   for l, y, r in frets):
            continue
        edge = (a.x + 3*b.x + 3*c.x + d.x)/8 + (.5 if right else -.5) * path["width"]
        lines[round((a.y+d.y)/2, 1)].append((a.x, edge, right))
    checks = []
    for y, marks in lines.items():
        marks.sort()
        for (_, x, closed), (_, next_x, end) in zip(marks, marks[1:]):
            if closed and not end:
                checks.append(dict(x_mm=round(x/MM, 2), y_mm=round(y/MM, 2),
                                   gap_mm=round((next_x-x)/MM, 3)))
    return dict(curves=sum(map(len, lines.values())), pairs=len(checks),
                tightest=min(checks, key=lambda v: v["gap_mm"], default=None),
                review=[v for v in checks if v["gap_mm"] < minimum])


def _staff_proof(drawings, values, scale, elements, ids, tracks, first, where):
    """Check every stave in every measure, even on all-rest pages with a title."""
    lengths = [n for t in tracks for n in _staff_lines(t)]
    expected = sum(lengths)
    lines = [p["rect"] for p in drawings if p["type"] == "s" and p["rect"].height < .01]
    positions = {}
    for i in ids:
        # MuseScore's mpos units are 1/200 pt. A4 media box rounding moves
        # the rendered lines vertically by a small fraction of a point.
        x, y, w, h = [float(elements[i].get(key))/200 for key in ("x", "y", "sx", "sy")]
        ys = sorted(r.y0 for r in lines if abs(r.x0-x) < .5 and abs(r.x1-x-w) < .5
                    and y-1 <= r.y0 <= y+h+1)
        if len(ys) != expected:
            raise ValueError(f"{where} · 第 {i+first} 小节正文谱线不符 {len(ys)}/{expected}")
        left, right = round(x*scale), round((x+w)*scale)
        positions[i] = []
        start = 0
        for n in lengths:
            staff = ys[start:start+n]
            start += n
            positions[i].append((staff[0], staff[-1]))
            # TAB digits knock holes in individual lines. Require visible
            # ink on each line, not an uninterrupted horizontal stroke.
            for ly in staff:
                z = round(ly*scale)
                strip = values[z-2:z+2, left:right]
                if not strip.size or (strip.min(axis=0) < 210).mean() < .20:
                    raise ValueError(f"{where} · 第 {i+first} 小节正文谱线被遮挡或缺失")
    return positions


def _segment_x(i, tick, page, by_ms, starts, times, doc):
    offset = (tick-starts[i])*60 / doc["ppq"] / doc["bars"][i]["bpm"]
    stamp = round(1000*(times[i]+offset))
    for delta in (0, -1, 1, -2, 2, -3, 3):
        item = by_ms.get(stamp + delta)
        if item is not None and int(item.get("page")) == page.number:
            return float(item.get("x")) / 200
    return None


def _fret_anchors(doc, tracks, starts):
    indices = {}
    n = 0
    for tr in tracks:
        n += len(_staff_lines(tr))
        if tr["kind"] in STRINGS:
            indices[tr["id"]] = n-1, len(tr["tuning"])
    anchors = defaultdict(list)
    for e in doc["events"]:
        if e["track"] in indices:
            i = bisect_right(starts, e["t"])-1
            anchors[i].append((*indices[e["track"]], e))
    return anchors


def _text_mask(page, scale, spans, where):
    """Repaint only the converter's embedded Identity-H glyphs on a blank page.

    A white rectangle can hide PDF text without changing the text trace.
    Copy the page's font resources in memory and discard all drawing operators,
    including any later overprint. Do not modify either file being compared.
    """
    import pymupdf as pdf
    import numpy as np
    fonts = {name: key for _, _, _, name, key, enc in page.get_fonts()
             if enc == "Identity-H" and re.fullmatch(r"F[0-9]+", key)}
    stream = []
    for span in spans:
        font = fonts.get(span["font"])
        if not font or span["dir"] != (1.0, 0.0):
            raise ValueError(f"{where} · TAB 字体或方向与制版环境不符")
        for _, gid, (x, y), _ in span["chars"]:
            stream.append(f'BT /{font} {span["size"]:.5f} Tf 1 0 0 1 {x:.5f} '
                          f'{page.rect.height-y:.5f} Tm <{gid:04X}> Tj ET\n')
    with pdf.open() as blank:
        blank.insert_pdf(page.parent, from_page=page.number, to_page=page.number,
                         links=False, annots=False)
        target = blank[0]
        ref = blank.get_new_xref()
        blank.update_object(ref, "<<>>")
        blank.update_stream(ref, "".join(stream).encode("ascii"))
        target.set_contents(ref)
        pix = target.get_pixmap(matrix=pdf.Matrix(scale, scale), colorspace=pdf.csGRAY)
        return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)


def _tab_proof(page, values, scale, anchors, staff, by_ms, starts, times, doc, first, where, marks):
    """Independent onset positions, plus final ink coverage of each rendered digit."""
    labels = {tuple(box) for m in marks for box in m["line_boxes_pt"]}
    frets, spans = [], []
    for span in page.get_texttrace():
        txt = "".join(chr(c[0]) for c in span["chars"])
        x, y, right, bottom = span["bbox"]
        if span["font"] == "FreeSans" and (txt.isdecimal() or txt == "X"):
            frets.append((txt, (x+right)/2, (y+bottom)/2, span["size"]))
        elif not ("Italic" in span["font"] and tuple(round(v, 2) for v in span["bbox"]) in labels):
            continue
        spans.append(span)
    checked = 0
    for i, lines in staff.items():
        for n, strings, e in anchors.get(i, ()):
            x = _segment_x(i, e["t"], page, by_ms, starts, times, doc)
            top, bottom = lines[n]
            step = (bottom-top) / (strings-1)
            y = top + (e["string"]-1)*step
            want = "X" if e.get("dead") else str(e["fret"])
            candidates = [(abs(cx-x), k) for k, (text, cx, cy, size) in enumerate(frets)
                          if x is not None and text == want and abs(cx-x) <= .55*size and abs(cy-y) <= .45*step]
            if not candidates:
                raise ValueError(f"{where} · 第 {i+first} 小节 {e['id']} TAB 第 {e['string']} 弦品位 {want} 缺失或错位")
            del frets[min(candidates)[1]]
            checked += 1
    if not spans:
        return dict(attacks=checked, glyphs=0)
    mask = _text_mask(page, scale, spans, where)
    glyphs = 0
    for span in spans:
        for code, _, _, box in span["chars"]:
            if chr(code).isspace():
                continue
            left, top, right, bottom = [round(v*scale) for v in box]
            expected = mask[top:bottom, left:right]
            seen = values[top:bottom, left:right]
            # Allow anti-aliasing differences at contour edges and adjacent staff ink.
            ink = expected < 160
            if (not ink.any() or (seen[ink] < 220).mean() < .8 or (seen < 128).mean() > .9):
                kind = "击勾弦或推滑弦" if "Italic" in span["font"] else "TAB 品位"
                raise ValueError(f"{where} · {kind} {chr(code)} 在 ({box[0]:.1f}, {box[1]:.1f}) pt 字形被遮挡或残缺")
            glyphs += 1
    return dict(attacks=checked, glyphs=glyphs)


def _mark_proof(page, values, scale, marks, staff, by_ms, starts, times, doc, first, where):
    """Locate each italic label over its TAB beat and check ink, not just PDF text."""
    visible = []
    if not marks:
        return visible
    spans = [(s["bbox"], "".join(chr(c[0]) for c in s["chars"])) for s in page.get_texttrace()
             if "Italic" in s["font"] and s["type"] == 0 and s["opacity"] > .9]
    for mark in marks:
        i, n = mark["bar"], mark["staff"]
        if i not in staff:
            continue
        x = _segment_x(i, mark["tick"], page, by_ms, starts, times, doc)
        low, high = staff[i][n-2][1], staff[i][n-1][0]
        kind = "推弦或滑出" if mark["gesture"] else "击勾弦"
        error = f"{where} · 第 {i+first} 小节 {mark['ids']} {kind} {mark['text']} 未在 TAB 对应拍位显示"
        if x is None:
            raise ValueError(error)
        boxes = []
        for line in mark["lines"]:
            matches = [(rect[1], abs(rect[0]-x), j) for j, (rect, text) in enumerate(spans)
                       if text == line and low < (rect[1]+rect[3])/2 < high and abs(rect[0]-x) < 3]
            if not matches:
                raise ValueError(error)
            rect, _ = spans.pop(min(matches)[2])
            a, b, c, d = [round(v*scale) for v in rect]
            patch = values[b:d, a:c]
            if not patch.size or (patch < 192).mean() < .04:
                raise ValueError(error)
            boxes.append([round(v, 2) for v in rect])
            low = (rect[1]+rect[3])/2
        visible.append(dict(bar=i+first, ids=mark["ids"], text=mark["text"], gesture=mark["gesture"],
                            line_boxes_pt=boxes, bbox_pt=[op(box[j] for box in boxes)
                                                         for j, op in enumerate((min, min, max, max))]))
    return visible


def _proof(dest, doc, tr, pages, elements, gap, opt, source, marks, by_ms, times):
    import pymupdf as pdf
    import numpy as np
    book, turns = [], []
    num = int(not is_pickup(doc))
    tracks = [tr] if tr else doc["tracks"]
    starts = starts_of(doc)
    anchors = _fret_anchors(doc, tracks, starts)
    with pdf.open(dest) as d, pdf.open(source) as raw:
        if len(d) != pages[-1] or len(raw) != len(d):
            raise ValueError(f"{dest.name} · 发布后实页数不符")
        for index, page in enumerate(d, 1):
            where = f"{dest.name} · 第 {index} 页"
            if abs(page.rect.width-210*MM) > .1 or abs(page.rect.height-297*MM) > .1:
                raise ValueError(f"{where} · 发布后页面不是 A4")
            ids = [i for i, v in enumerate(pages) if v == index]
            scale = min(1640 / page.rect.width, 2360 / page.rect.height)
            pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale), colorspace=pdf.csGRAY)
            values = np.frombuffer(pix.samples_mv, dtype=np.uint8).reshape(pix.height, pix.width)
            rows = np.flatnonzero(values.min(axis=1) < 192)
            cols = np.flatnonzero(values.min(axis=0) < 192)
            if not rows.size or not cols.size:
                raise ValueError(f"{dest.name} · 第 {index} 页无内容")
            margins = [round(float(n) / scale / MM, 2) for n in
                       (cols[0], rows[0], pix.width - 1 - cols[-1], pix.height - 1 - rows[-1])]
            if min(margins) < 1:
                raise ValueError(f"{dest.name} · 第 {index} 页有裁切风险 {margins}")
            drawings = page.get_drawings()
            staff = _staff_proof(drawings, values, scale, elements, ids, tracks, num, where)
            visible = _mark_proof(page, values, scale, marks, staff, by_ms, starts, times, doc, num, where)
            # _publish only adds header and footer. Compare rendered pixels
            # independently of text extraction, including partially erased notes.
            original = raw[index-1]
            original.set_mediabox(pdf.Rect(0, 0, 210*MM, 297*MM))
            before = original.get_pixmap(matrix=pdf.Matrix(scale, scale), colorspace=pdf.csGRAY)
            original_ink = np.frombuffer(before.samples_mv, dtype=np.uint8).reshape(before.height, before.width)
            body = slice(round(96*scale) if index == 1 else 0, round(797*scale))
            if (values.shape != original_ink.shape or np.any(values > original_ink)
                    or not np.array_equal(values[body], original_ink[body])):
                raise ValueError(f"{where} · 发布后正文与制版页渲染不符，检查遮挡或残缺")
            book.append(dict(page=index, bars=[ids[0]+num, ids[-1]+num],
                             systems=len({elements[i].get("y") for i in ids}),
                             staves_checked=sum(len(s) for s in staff.values()),
                             visible_legato=[m for m in visible if not m["gesture"]],
                             visible_bends_slides=[m for m in visible if m["gesture"]],
                             margins_mm_LTRB=margins,
                             widths_mm=[round(float(elements[i].get("sx")) / 200 / MM, 2) for i in ids],
                             screen_sha256=hashlib.sha256(pix.samples_mv).hexdigest()))
            if any(t["kind"] in STRINGS for t in tracks):
                book[-1]["tab_ink"] = _tab_proof(page, values, scale, anchors, staff, by_ms, starts,
                                                 times, doc, num, where, visible)
                book[-1]["tab_gap"] = _tab_gaps(page, opt.get("minTabGapMm", .35), drawings)
            if index > 1:
                i = ids[0]
                item = gap(i)
                boundary = i-1+num
                spread = boundary in opt.get("spreadAfter", ())
                avoid = boundary in opt.get("avoidTurnAfter", ())
                short = not item["rest_s"] or item["rest_s"] < opt.get("minTurnSeconds", .5)
                risk = "连续演奏，单页需重排。将相邻两页并排预展，长连续段需协助翻页。"
                if spread:
                    risk = "按指定页界并排预展，演奏前核实实际装订和视距。"
                elif avoid:
                    risk = "仍在指定避翻处换页，须调整版式或提前预展。"
                elif not tr:
                    risk = "总谱跟读，连续段提前展开相邻页。实奏请用分谱。"
                elif short and item["rest_s"]:
                    risk = "空隙短于筛查阈值，核对前后乐句，需重排或预展。"
                elif item["rest_s"] > 0:
                    risk = "按实速校验持音、换把、换气及再入，时间不足时预展相邻页。"
                turns.append(dict(from_page=index-1, to_page=index, bars=[i-1+num, i+num],
                                  spread=spread, avoid_conflict=avoid, short_window=short,
                                  duplex_right_first_turn=(index % 2 == 0), plan=risk, **item))
    return book, turns


def produce(doc: dict, out: Path) -> dict:
    """Write a new XML/PDF set. The caller owns run staging and evidence storage."""
    options = layout_settings(doc)
    exe = os.environ.get("BT_MUSESCORE")
    if not exe or not Path(exe).is_file():
        raise FileNotFoundError("未找到 BT_MUSESCORE，请初始化 MuseScore 4 后重试")
    exe = str(Path(exe).resolve())
    out = out.resolve()
    scores = {}
    count = sum(2 if t["kind"] in STRINGS or t["kind"] == "keys" else 1 for t in doc["tracks"])
    names = set()
    for tr in [None] + doc["tracks"]:
        name = tr["id"] if tr else "full"
        if (not re.fullmatch(r"[\w.-]+", name) or name.startswith(".") or name.endswith(".") or
                name.casefold() in names or Path(name).is_reserved()):
            raise ValueError(f"非法或重复分谱名 {name!r}")
        names.add(name.casefold())
        path = out / "MusicXML" / (name + ".musicxml")
        pdf = out / ("02_分谱" if tr else "01_总谱") / (name + ".pdf")
        if path.exists() or pdf.exists():
            raise FileExistsError(f"请使用新版本，拒绝覆盖 {name}")
        mm = options.get(name, {}).get("staffMm", 7.25 if tr else round(min(6, 63 / count), 3))
        scores[name] = tr, path, pdf, mm
    for folder in ["MusicXML", "01_总谱", "02_分谱"]:
        (out / folder).mkdir(exist_ok=True, parents=True)
    reports = {}
    with TemporaryDirectory(prefix="layout-", dir=out) as work:
        tmp = Path(work)
        directory = {}
        markers = {}
        jobs = []
        for name, (tr, path, dest, mm) in scores.items():
            tracks = [tr] if tr else doc["tracks"]
            write_xml(doc, path, tracks, mm)
            stats = verify_xml(doc, path, name if tr else None)
            folder = directory[name] = tmp / f"p{len(directory)}"
            folder.mkdir()
            src, markers[name] = _print_source(doc, tracks, path, folder, stats)
            jobs.append((src, [folder / "raw.mscz"]))
            reports[name] = dict(xml=stats, staff_mm=mm, screen_staff_px=round(mm * 1640 / 210, 1))
        _convert(exe, tmp, jobs)
        jobs = []
        layouts = {}
        def outputs(folder, tag):
            return [folder / f"{tag}.{ext}" for ext in ("pdf", "mpos", "spos")]

        for name, (tr, path, dest, mm) in scores.items():
            folder = directory[name]
            src, styled = folder / "raw.mscz", folder / "print.mscz"
            opt = options.get(name, {})
            _prepare(src, styled, reports[name]["xml"], mm, tr is None, _breaks(doc, tr, opt).items(),
                     opt.get("measureSpacing"), markers[name])
            jobs.append((styled, outputs(folder, "print")))
        _convert(exe, tmp, jobs)
        jobs = []
        for name, (tr, path, dest, mm) in scores.items():
            folder = directory[name]
            times, gap = _timing(doc, tr)
            pages, elements, drift = _measure_map(folder / "print.mpos", doc, times)
            layouts[name] = times, gap, pages, elements, drift
            opt = options.get(name, {})
            base = _breaks(doc, tr, opt)
            pickup_ends = {i+2 for i, _ in _pickup_breaks(doc, tr)}
            variants = []
            rows = _systems(elements)
            orphan = _orphan_breaks(rows, base)
            if orphan:
                variants.append(("orphans", mm, orphan))
            if pages[-1] > 1 and tr:
                seen = {tuple(i-1 for i in range(1, len(pages)) if pages[i] != pages[i-1])}
                for tag, reserve in (("systems", 0), ("phrases", 0), ("buffer", .25), ("reserve", .75)):
                    if reserve and _forced_pages(opt):
                        continue
                    cuts = dict(_balance(pages, elements, gap, doc, opt, pickup_ends,
                                         tag != "systems", reserve))
                    if cuts and tuple(cuts) not in seen:
                        seen.add(tuple(cuts))
                        # Page-turn candidates otherwise lose the earlier orphan fix.
                        if reserve and rows[-1] - rows[-2] == 1:
                            tail = _orphan_breaks(rows[-3:], base | cuts)
                            cuts = tail | cuts
                        variants.append((tag, mm, cuts))
            elif (not tr and pages[-1] == 2 and pages.count(2) == 1 and mm > 5.4
                  and "staffMm" not in opt and not _forced_pages(opt)):
                variants.append(("compact", 5.4, {}))
            layouts[name] += (variants, pickup_ends)
            for tag, size, cuts in variants:
                path_native = folder / (tag + ".mscz")
                _prepare(folder / "raw.mscz", path_native, reports[name]["xml"], size,
                         tr is None, (base | cuts).items(), opt.get("measureSpacing"), markers[name])
                jobs.append((path_native, outputs(folder, tag)))
        if jobs:
            _convert(exe, tmp, jobs)
        for name, (tr, path, dest, mm) in scores.items():
            folder = directory[name]
            times, gap, pages, elements, drift, variants, pickup_ends = layouts[name]
            opt = options.get(name, {})
            tag = "print"
            initial_pages = pages[-1]
            for alt_tag, size, _ in variants:
                alt, glyphs, delta = _measure_map(folder / (alt_tag + ".mpos"), doc, times)
                if (alt[-1] <= initial_pages + int(initial_pages > 1) and
                        _cost(alt, glyphs, gap, doc, opt, pickup_ends) <
                        _cost(pages, elements, gap, doc, opt, pickup_ends)):
                    pages, elements, drift = alt, glyphs, delta
                    tag = alt_tag
                    reports[name].update(staff_mm=size, screen_staff_px=round(size * 1640 / 210, 1))
            source = folder / (tag + ".pdf")
            _publish(source, dest, doc, tr, pages)
            by_ms = _positions(folder / (tag + ".spos"))
            book, turns = _proof(dest, doc, tr, pages, elements, gap, opt, source, markers[name], by_ms, times)
            spacing = _spacing(by_ms, doc, tr, times, pages)
            rows = _systems(elements)
            first = int(not is_pickup(doc))
            line_ends = {i-1+first for i in rows[1:-1]}
            page_ends = {t["bars"][0] for t in turns}
            missing = (_forced_pages(opt)-page_ends) | (set(opt.get("lineAfter", ())) - line_ends)
            if missing:
                raise ValueError(f"{name} · 渲染器未落实指定断行或断页 {sorted(missing)}")
            reports[name].update(pages=book, turns=turns, max_time_error_ms=drift,
                                 layout=opt, variant=tag,
                                 legato=dict(xml_pairs=reports[name]["xml"]["legato"],
                                             native_labels=sum(not m["gesture"] for m in markers[name]),
                                             visible_actions=sum(len(m["ids"]) for p in book
                                                                 for m in p["visible_legato"])),
                                 zero_turns=[t["bars"][0] for t in turns if not t["rest_s"] and not t["spread"]],
                                 split_pickups=[i-1+first for i in rows[1:-1] if i in pickup_ends],
                                 single_bar_systems=[i+first for i, j in zip(rows, rows[1:]) if j-i == 1],
                                 single_bar_pages=[p["page"] for p in book if p["bars"][0] == p["bars"][1]],
                                 avoid_conflicts=sorted(page_ends.intersection(opt.get("avoidTurnAfter", ()))),
                                 tab_review_pages=[p["page"] for p in book if p.get("tab_gap", {}).get("review")],
                                 bars_per_system=[j-i for i, j in zip(rows, rows[1:])],
                                 revised_breaks=tag != "print", rhythm_spans=spacing)
    return dict(scores=reports, pickup=is_pickup(doc),
                proof="A4 矢量，iPad Air 5 竖屏整页按 1640×2360 模拟。逐页比对发布前后正文，逐小节检查各谱表谱线与 TAB 击勾弦、推弦及滑出文字。实印、设备与真人原速待核。",
                bends="TAB 推弦从拨弦起算，q 为四分音符，↑ 推起，↓ 回落，箭头后的音程相对原品位，@ 后为到位时间，短横线至下一次动作开始。连续箭头不重拨。滑出方向不指定落音。",
                turn_method="谱面持续时值含全部声部，不用试奏门限缩短。翻页空隙按速度图逐段相加。弱起编号为 0。",
                screening="默认标记空隙不足 0.5 秒和相邻 TAB 续音括号间距不足 0.35 mm。仅筛查同线矢量括号，未检出不代表通过。阈值见各谱 layout。",
                spacing_method="按相同拍号、起音与时长组合，比较每小节首末起音列中心横距。记录组内最窄与最宽小节号、毫米及比值。")

