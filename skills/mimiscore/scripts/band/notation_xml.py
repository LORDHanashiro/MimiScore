"""MusicXML 4.0 export and independent sounding-note readback for bt/1."""
from bisect import bisect_right
from collections import defaultdict
from fractions import Fraction
from functools import lru_cache
from itertools import accumulate
from xml.etree import ElementTree as ET
import json
import math

STRINGS = {"guitar", "bass"}
DRUMS = {35: ("F", 4), 36: ("F", 4), 37: ("C", 5), 38: ("C", 5),
         39: ("B", 4), 40: ("C", 5), 41: ("G", 4), 42: ("G", 5),
         43: ("A", 4), 44: ("D", 4), 45: ("B", 4), 46: ("G", 5),
         47: ("D", 5), 48: ("E", 5), 49: ("A", 5), 50: ("F", 5),
         51: ("F", 5), 52: ("B", 5), 53: ("E", 5), 55: ("A", 5),
         57: ("B", 5), 59: ("F", 5)}
CYMBALS = {37, 42, 44, 46, 49, 51, 52, 53, 55, 57, 59}
TYPES = "whole half quarter eighth 16th 32nd 64th 128th 256th".split()
NATURAL = {n: i for n, i in zip("CDEFGAB", [0, 2, 4, 5, 7, 9, 11])}


def put(node, tag, value=None, **attrs):
    e = ET.SubElement(node, tag, {k.replace("_", "-"): str(v) for k, v in attrs.items()})
    if value is not None:
        e.text = str(value)
    return e


def spelling(midi, key):
    """Prefer the key's diatonic spelling, including B# / Cb at extreme keys."""
    order = "FCGDAEB" if key >= 0 else "BEADGCF"
    altered = order[:abs(key)]
    sign = -1 if key < 0 else 1
    for prefer in (True, False):
        for letter, natural in NATURAL.items():
            delta = (midi - natural + 6) % 12 - 6
            preferred = sign if letter in altered else 0
            if (prefer and delta == preferred) or (not prefer and delta in (0, sign)):
                return letter, delta, (midi - natural - delta) // 12 - 1
    raise ValueError(f"无法记谱 MIDI {midi}")


def pitch(node, midi, key=0, prefix=""):
    step, alter, octave = spelling(midi, key)
    if not 0 <= octave <= 9:
        raise ValueError(f"书写音高 {midi} 超出 MusicXML 八度范围")
    put(node, prefix + "step", step)
    if alter:
        put(node, prefix + "alter", alter)
    put(node, prefix + "octave", octave)


def note_name(n):
    letter, delta, octave = spelling(n, 0)
    return letter + ("#" if delta else "") + str(octave)


def bend_amount(e):
    if not e.get("bend") or e.get("slide"):
        return 0
    peak = max(v for _, v in e["bend"])
    return e.get("bendTarget", math.floor(peak * 2 + .5) / 2 if peak >= .25 else 0)


def _bend_path(e):
    """Keep each turn and plateau on one attack. Times are quarter notes.

    Use half-semitone resolution and cap at the written target. A pre-bend
    has no sounding origin. The unabridged performance remains in metadata.
    """
    peak = bend_amount(e)
    if not peak:
        return []
    high = min(peak, max(v for _, v in e["bend"]))

    def level(v):
        if v <= 0:
            return 0
        if v >= high or v > high - min(.25, high/2):
            return peak
        return min(peak, math.floor(v * 2 + .5) / 2)

    points = [(round(t*e["d"]/960, 9), level(v)) for t, v in e["bend"]]
    initial = points[0][1]
    path = [(0, 0, None, initial)] if initial else []
    for (a, origin), (b, target) in zip(points, points[1:]):
        if origin == target:
            continue
        if path:
            start, end, old, _ = path[-1]
            if end == a and old is not None and (origin-old)*(target-origin) > 0:
                # Intermediate samples on a continuous ramp are not new actions.
                path.pop()
                a, origin = start, old
        path.append((a, b, origin, target))
    return path


def _bend_steps(e):
    steps = []
    for _, _, origin, target in _bend_path(e):
        if origin is None:
            steps.append(("pre-bend", target))
        else:
            steps.append(("release" if target < origin else "", round(abs(target-origin), 6)))
    return steps


def _interval(amount):
    return {.5: "¼", 1: "½", 2: "full"}.get(amount, f"{amount/2:g}")


def technique(e, *, tab=False):
    if not e.get("string"):
        return ""
    if e.get("slide"):
        return "sl." + ("↗" if e["slide"] == "up" else "↘")
    path = _bend_path(e)
    if not path:
        return ""

    def at(q):
        return f"{q:.2f}".rstrip("0").rstrip(".") + "q"

    label = ""
    previous = 0
    for start, end, origin, target in path:
        if origin is None:
            label = "pre " + _interval(target)
            continue
        if tab:
            if start > previous:
                label += ("–" if label else "") + at(start)
            label += "↑" if target > origin else "↓"
            if target:
                label += _interval(target)
            label += "@" + at(end)
        elif target > origin:
            if not label:
                # Fixed musical time, independent of the tail of the note.
                rise = end - start
                label = ("quick " if rise <= .5 else "slow " if rise >= 1.25 else "")
            label += "↑" + _interval(target)
        else:
            label += " rel." + (" to " + _interval(target) if target else "")
        previous = end
    if tab and path[-1][3] and previous < e["d"]/960:
        label += " hold"
    return label


def _technique_plan(m, events, lo, hi):
    # Mark adjacent palm-muted attacks once per run and show its exact extent.
    labels = defaultdict(set)
    muted = {}
    # Slide out of the last tied fragment, even across a bar line.
    final = {}
    counts = defaultdict(int)
    for note in m.findall("note[pitch]"):
        if note.findtext("staff") != "1":
            continue
        key, _, pos = note.get("id", "").split("_")
        counts[int(pos)] += 1
        if note.find('tie[@type="start"]') is None:
            final[key] = int(pos)
    for e in events:
        t = e["t"]
        if lo <= t < hi and e.get("palmMute"):
            muted[t] = max(muted.get(t, 0), min(hi, t + e["d"]))
        if e.get("slide"):
            t = final.get("E" + e["id"].encode().hex(), -1)
        if not lo <= t < hi:
            continue
        if mark := technique(e):
            if counts[t] > 1:
                mark = f"S{e['string']} {mark}"
            labels[t].add(mark)
    ranges = []
    for t, end in sorted(muted.items()):
        if ranges and ranges[-1][1] == t:
            ranges[-1][1] = end
        else:
            ranges.append([t, end])
    dashes = {}
    for t, end in ranges:
        labels[t].add("P.M.")
        if end > muted[t]:
            dashes[t] = "start"
            dashes[end] = "stop"
    for tick in sorted(set(labels) | set(dashes)):
        yield tick - lo, "  ".join(sorted(labels[tick])), dashes.get(tick)


def _technique_lines(m, events, lo, hi):
    index = list(m).index(m.find("note"))
    for offset, text, dash in _technique_plan(m, events, lo, hi):
        d = ET.Element("direction", placement="above")
        m.insert(index, d)
        index += 1
        if text:
            put(put(d, "direction-type"), "words", text, font_size=8, font_style="italic")
        if dash:
            put(put(d, "direction-type"), "dashes", type=dash, number=1)
        if offset:
            put(d, "offset", offset)
        put(d, "staff", 1)


def starts_of(doc):
    return list(accumulate((b["ticks"] for b in doc["bars"]), initial=0))


def is_pickup(doc):
    b = doc["bars"][0]
    return b["ticks"] * b["den"] < doc["ppq"] * 4 * b["num"]


def targets(e):
    for i, (dt, n) in enumerate(e.get("targets") or [[0, e["n"]]]):
        stop = e["targets"][i+1][0] if i + 1 < len(e.get("targets", [])) else e["d"]
        yield e["t"] + dt, e["t"] + stop, n


def _check_targets(e, kind):
    ts = e.get("targets", [])
    if not isinstance(ts, list) or (ts and (ts[0] != [0, e["n"]] or (kind != "voice" and len(ts) > 1))):
        raise ValueError(f'{e["id"]} · 首个 targets 应与实音一致，仅人声允许多个音高目标')


def _part_list(parent, tracks, events):
    instruments = put(parent, "part-list")
    for i, tr in enumerate(tracks, 1):
        p = put(instruments, "score-part", id=f"P{i}")
        put(p, "part-name", tr["name"])
        put(p, "part-abbreviation", tr.get("abbr") or tr["name"])
        drum = tr["kind"] == "drums"
        notes = sorted({e["n"] for e in events[tr["id"]]}) if drum else [None]
        for n in notes:
            obj = put(p, "score-instrument", id=f"P{i}-I{n or 0}")
            put(obj, "instrument-name", f"GM {n}" if drum else tr["name"])
        for n in notes:
            ins = put(p, "midi-instrument", id=f"P{i}-I{n or 0}")
            k = (i - 1) % 15 + 1
            put(ins, "midi-channel", 10 if drum else k + (k >= 10))
            put(ins, "midi-program", tr["program"] + 1)
            if drum:
                put(ins, "midi-unpitched", n + 1)


def _attributes(m, doc, tr, b, first):
    attrs = put(m, "attributes")
    kind = tr["kind"]
    if first:
        put(attrs, "divisions", doc["ppq"])
        put(put(attrs, "key"), "fifths", 0 if kind == "drums" else doc["key"])
    meter = put(attrs, "time")
    put(meter, "beats", b["num"])
    put(meter, "beat-type", b["den"])
    if not first:
        return
    if kind in STRINGS or kind == "keys":
        put(attrs, "staves", 2)
    group = {"guitar": ["G", "TAB"], "bass": ["F", "TAB"],
             "keys": ["G", "F"], "drums": ["percussion"], "voice": ["G"]}[kind]
    for staff, sign in enumerate(group, 1):
        clef = put(attrs, "clef", number=staff)
        put(clef, "sign", sign)
        put(clef, "line", {"F": 4, "G": 2, "percussion": 2, "TAB": 5}[sign])
    if kind in STRINGS:
        details = put(attrs, "staff-details", number=2)
        put(details, "staff-lines", len(tr["tuning"]))
        for line, n in enumerate(tr["tuning"], 1):
            pitch(put(details, "staff-tuning", line=line), n, prefix="tuning-")
        trans = put(attrs, "transpose", number=1)
        put(trans, "diatonic", 0)
        put(trans, "chromatic", 0)
        put(trans, "octave-change", -1)


def _bar_label(doc, i):
    bar = doc["bars"][i]
    text = str(bar.get("label") or "")
    # Some importers replace a bar's only measured rest by the whole-rest glyph.
    if i == 0 and is_pickup(doc):
        mark = "弱起 " + str(Fraction(bar["ticks"], doc["ppq"] * 4))
        if mark not in text:
            text = (text + "  " + mark).strip()
    return text


def _directions(m, doc, tr, i, top):
    b = doc["bars"][i]
    if top and (not i or b["bpm"] != doc["bars"][i-1]["bpm"]):
        d = put(m, "direction", placement="above")
        met = put(put(d, "direction-type"), "metronome")
        put(met, "beat-unit", "quarter")
        put(met, "per-minute", b["bpm"])
        put(d, "sound", tempo=b["bpm"])
    if top and _bar_label(doc, i):
        d = put(m, "direction", placement="above")
        put(put(d, "direction-type"), "rehearsal", _bar_label(doc, i), font_size=10)
    if not i and tr["kind"] in STRINGS:
        d = put(m, "direction", placement="above")
        put(put(d, "direction-type"), "words",
            " ".join(map(note_name, tr["tuning"])), font_size=8)
        put(d, "staff", 1)


def _key_staff(e):
    hand = e.get("hand", "L" if e["n"] < 60 else "R")
    if hand not in ("L", "R"):
        raise ValueError(f'{e["id"]} · hand 须为 L 或 R')
    return 2 if hand == "L" else 1


def _legato(events):
    """Explicit hammer/pull destinations, linked by string, even across measures."""
    links = defaultdict(list)
    following = {}
    for e in sorted(events, key=lambda a: -a["t"]):
        s = e["string"]
        if e.get("legatoToNext"):
            dest = following.get(s)
            if (not dest or dest["t"] != e["t"] + e["d"] or dest["fret"] == e["fret"]
                    or e.get("dead") or dest.get("dead")):
                raise ValueError(f'{e["id"]} · 击勾弦须接同弦相邻的不同品位')
            tag = "hammer-on" if dest["fret"] > e["fret"] else "pull-off"
            links[e["id"]].append((tag, "start"))
            links[dest["id"]].insert(0, (tag, "stop"))
        following[s] = e
    return links


def _lanes(events, tr):
    """Keep independent releases separate. More than four layers split into tied chords."""
    lanes = defaultdict(list)
    ends = defaultdict(lambda: [0] * 4)
    string = tr["kind"] in STRINGS
    for e in sorted(events, key=lambda x: (x["t"], -x["n"], -x["d"])):
        _check_targets(e, tr["kind"])
        if string and tr["tuning"][-e["string"]] + e["fret"] != e["n"]:
            raise ValueError(f'{e["id"]} 弦品与实音不符')
        staff = _key_staff(e) if tr["kind"] == "keys" else 1
        foot = tr["kind"] == "drums" and e["n"] in (35, 36, 44)
        start, stop = e["t"], e["t"] + e["d"]
        # Independent hand/foot releases can use two voices per stem direction.
        # Keep the original durations: no artificial common release on a unison hit.
        choices = (int(foot), int(foot)+2) if tr["kind"] == "drums" else range(4)
        lane = next((k for k in choices if ends[staff][k] == stop and
                     lanes[staff, k][-1][3]["t"] == start), None)
        if lane is None:
            lane = next((k for k in choices if ends[staff][k] <= start), choices[-1])
        ends[staff][lane] = max(stop, ends[staff][lane])
        for a, b, n in targets(e):
            lanes[staff, lane].append((a, b, n, e))
    if string:
        for (_, k), segs in list(lanes.items()):
            lanes[2, k] = segs
    return lanes


@lru_cache(maxsize=8)
def _vocabulary(q):
    vocab = []
    for i, typ in enumerate(TYPES):
        for dotted, triple, ratio in [(0, False, (1, 1)), (1, False, (3, 2)), (0, True, (2, 3))]:
            num, den = ratio
            val, rem = divmod(q * 4 * num, den << i)
            if not rem and val > 0:
                vocab.append((val, typ, dotted, triple))
    return sorted(vocab, reverse=True)


def _rhythm(start, stop, q, b):
    vocab = _vocabulary(q)
    grid = min(v[0] for v in vocab if not v[3])
    beat = q * 4 // b["den"]
    if b["num"] > 3 and not b["num"] % 3 and b["den"] >= 8:
        beat *= 3
    while start < stop:
        size = stop - start
        if start % beat and start // beat != (stop-1) // beat:
            size = beat - start % beat
        # Within a beat stay in the triplet family until the next aligned boundary.
        if start % grid or (start + size) % grid:
            unit = math.gcd(q, math.gcd(start, size))
            if unit * 3 <= q * 2 and unit % grid:
                size = min(size, q - start % q)
        for length, typ, dot, triple in vocab:
            if length > size:
                continue
            if triple and not (start % grid or size % grid):
                continue
            if not triple and (start % grid or size % grid) and size < q:
                continue
            if size != length and size - length < vocab[-1][0]:
                continue
            if start % beat == 0 and length > beat and length % beat and length != size:
                continue
            yield start, length, typ, dot, triple
            start += length
            break
        else:
            raise ValueError(f'谱面无法精确分解时值，拍位 {start} 剩 {size} tick')


def _exact_triplets(cuts, q):
    """Keep a complete triplet intact even when its middle member straddles a beat."""
    triples = {d: typ for d, typ, _, triple in _vocabulary(q) if triple}
    spans = {3 * d for d in triples}
    grid = min(d for d, _, _, triple in _vocabulary(q) if not triple)
    run, exact = {}, {}
    for x, y in zip(cuts, cuts[1:]):
        if y - x not in triples or (not run and (x - cuts[0]) % grid):
            run.clear()
            continue
        run[x] = triples[y-x]
        elapsed = y - next(iter(run))
        if elapsed in spans:
            exact.update(run)
            run.clear()
        elif not elapsed % grid:
            run.clear()
    return exact


def _triplet_cuts(cuts, q):
    """Complete an open group inside a held note or a rest, before beat splitting."""
    exact = _exact_triplets(cuts, q)
    vocab = _vocabulary(q)
    triples = {d for d, _, _, triple in vocab if triple}
    regular = {d for d, _, _, triple in vocab if not triple}
    grid = min(regular)
    inserted = []
    start = None
    for x, y in zip(cuts, cuts[1:]):
        if x in exact:
            start = None
            continue
        if start is not None:
            # Existing boundaries always take priority. A split is possible
            # only if the remainder fits the ordinary notation grid exactly.
            ends = [start + 3*d for d in triples if x < start + 3*d < y
                    and start + 3*d - x in triples and not (y-start-3*d) % grid]
            if ends:
                close = min(ends, key=lambda z: (y-z not in regular, abs(z-start-q), z))
                inserted.append(close)
                start = None
                continue
            if y-x not in triples or not (y-start) % grid:
                start = None
        if start is None and not (x-cuts[0]) % grid and y-x in triples:
            start = x
    if inserted:
        cuts = sorted(cuts + inserted)
        exact = _exact_triplets(cuts, q)
    return cuts, exact


def _slices(segs, lo, hi, q, b, strings=False):
    cuts = sorted({lo, hi} | {x for a, z, *_ in segs for x in (max(a, lo), min(z, hi))})
    cuts, exact = _triplet_cuts(cuts, q)
    for x, y in zip(cuts, cuts[1:]):
        active = sorted((t for t in segs if t[0] <= x < t[1]), key=lambda t: t[2])
        if x in exact:
            yield x, y-x, exact[x], 0, True, active
            continue
        # A short pickup to a syncopated sustain can leave a chain of tiny
        # parenthesized frets. Prefer a single tie on the half-beat, only if
        # both fragments are exact binary notes and this actually saves a tie.
        if strings and active and b["den"] == 4 and b["num"] >= 2:
            step = q // 2
            split = x + step - (x-lo) % step
            plain = {d: typ for d, typ, dot, triple in _vocabulary(q) if not dot and not triple}
            if ((split-lo) % q == step and split-x in plain and split-x < step
                    and y-split in plain and y-split >= q):
                yield x, split-x, plain[split-x], 0, False, active
                yield split, y-split, plain[y-split], 0, False, active
                continue
        for dx, d, typ, dot, triple in _rhythm(x-lo, y-lo, q, b):
            yield lo + dx, d, typ, dot, triple, active


def _tuplet_marks(parts, lo, q):
    """Close at the first complete 3:2 group, counting rests once."""
    spans = {d * 3 for d, _, _, triple in _vocabulary(q) if triple}
    start = None
    for x, length, _, _, triple, _ in parts:
        if not triple:
            if start is not None:
                raise ValueError(f"拍位 {start-lo} 的三连音组未闭合")
            yield []
            continue
        flags = []
        if start is None:
            start = x
            flags.append("start")
        span = x + length - start
        if span in spans:
            flags.append("stop")
            start = None
        yield flags
    if start is not None:
        raise ValueError(f"拍位 {start-lo} 的三连音组未闭合")


def _write_voice(m, pid, tr, staff, lane, segs, lo, hi, doc, b, multi, links):
    kind = tr["kind"]
    tab = kind in STRINGS and staff == 2
    voice = 4 * (staff - 1) + lane + 1
    dual = kind in STRINGS or kind == "keys"
    # A tacet pickup needs a counted rest, including in the individual parts.
    if not segs and (hi-lo)*b["den"] == doc["ppq"]*4*b["num"]:
        obj = put(m, "note", **({"print-object": "no"} if tab else {}))
        put(obj, "rest", measure="yes")
        put(obj, "duration", hi - lo)
        put(obj, "voice", voice)
        if dual:
            put(obj, "staff", staff)
        return
    parts = list(_slices(segs, lo, hi, doc["ppq"], b, kind in STRINGS))
    for (x, length, typ, dot, triple, active), tuplet in zip(parts, _tuplet_marks(parts, lo, doc["ppq"]), strict=True):
        for j, segment in enumerate(active or [None]):
            ties = []
            if segment:
                a, z, n, e = segment
                first, last = x == e["t"], x + length == e["t"] + e["d"]
                ident = "E" + e["id"].encode().hex() + f"_{staff}_{x}"
                obj = put(m, "note", id=ident, dynamics=0 if tab else round(100 * e["v"] / 90, 4))
                if tab:
                    put(obj, "cue")
                if j:
                    put(obj, "chord")
                if kind == "drums":
                    item = put(obj, "unpitched")
                    letter, octv = DRUMS.get(n, ("E", 5))
                    put(item, "display-step", letter)
                    put(item, "display-octave", octv)
                else:
                    pitch(put(obj, "pitch"), n + (12 if kind in STRINGS and not tab else 0), doc["key"])
                if x > a:
                    ties.append("stop")
                if x + length < z:
                    ties.append("start")
            else:
                obj = put(m, "note", **({"print-object": "no"} if tab else {}))
                put(obj, "rest")
            put(obj, "duration", length)
            if not tab:
                for tie in ties:
                    put(obj, "tie", type=tie)
            if segment and kind == "drums":
                put(obj, "instrument", id=f"{pid}-I{n}")
            put(obj, "voice", voice)
            put(obj, "type", typ)
            if dot:
                put(obj, "dot")
            if triple:
                tm = put(obj, "time-modification")
                put(tm, "actual-notes", 3)
                put(tm, "normal-notes", 2)
            # Per-note stem=none on beamed TAB can crash the 4.7 converter.
            # Suppress duplicate rhythm once on the print-only staff instead.
            if segment and not tab and (multi or kind == "drums"):
                put(obj, "stem", "down" if lane % 2 else "up")
            if segment:
                if kind == "drums":
                    head = "circle-x" if n == 46 else ("x" if n in CYMBALS else "normal")
                    put(obj, "notehead", head, parentheses="yes" if e.get("ghost") else "no")
                elif e.get("dead"):
                    put(obj, "notehead", "x")
            if dual:
                put(obj, "staff", staff)
            marks = ET.Element("notations")
            for tie in ties:
                put(marks, "tied", type=tie)
            if segment and len(e.get("targets", [])) > 1:
                if first or last:
                    put(marks, "slur", type="start" if first else "stop", number=lane + 1)
            if triple and not j:
                for flag in tuplet:
                    put(marks, "tuplet", type=flag, number=1)
            if segment and tab:
                tech = put(marks, "technical")
                put(tech, "string", e["string"])
                put(tech, "fret", e["fret"])
                for mark, edge in links.get(e["id"], ()):
                    if (first if edge == "stop" else last):
                        label = ("H" if mark == "hammer-on" else "P") if edge == "start" else ""
                        put(tech, mark, label, type=edge, number=e["string"])
                if first:
                    for action, amount in _bend_steps(e):
                        bend = put(tech, "bend")
                        put(bend, "bend-alter", amount)
                        if action:
                            put(bend, action)
            if segment and not tab:
                art = ET.Element("articulations")
                if first and e.get("staccato"):
                    put(art, "staccato")
                if first and e.get("accent"):
                    put(art, "accent")
                if last and e.get("slide"):
                    put(art, "doit" if e["slide"] == "up" else "falloff")
                if len(art):
                    marks.append(art)
                if first and e.get("palmMute"):
                    put(put(marks, "technical"), "other-technical", "P.M.")
            if len(marks):
                obj.append(marks)
            if segment and e.get("lyric") and first and not tab:
                lyric = put(obj, "lyric", number=1)
                put(lyric, "syllabic", "single")
                put(lyric, "text", e["lyric"])
                if not last:
                    put(lyric, "extend")


def write_xml(doc, dest, tracks, mm):
    starts = starts_of(doc)
    events = defaultdict(list)
    for e in doc["events"]:
        events[e["track"]].append(e)
    root = ET.Element("score-partwise", version="4.0")
    put(put(root, "work"), "work-title", doc["title"])
    ident = put(root, "identification")
    put(ident, "creator", doc["transcriber"], type="transcriber")
    meta = put(ident, "miscellaneous")
    put(meta, "miscellaneous-field", doc["edition"], name="edition")
    for tr in tracks:
        for e in events[tr["id"]]:
            if e.get("bend"):
                put(meta, "miscellaneous-field", json.dumps(e["bend"]), name=f'bend/{e["id"]}')
    defaults = put(root, "defaults")
    scale = put(defaults, "scaling")
    put(scale, "millimeters", mm)
    put(scale, "tenths", 40)
    page = put(defaults, "page-layout")
    put(page, "page-height", round(297 * 40 / mm, 4))
    put(page, "page-width", round(210 * 40 / mm, 4))
    margins = put(page, "page-margins", type="both")
    for side in ("left", "right", "top", "bottom"):
        put(margins, side + "-margin", round(16 * 40 / mm, 4))
    _part_list(root, tracks, events)
    for idx, tr in enumerate(tracks, 1):
        pid = f"P{idx}"
        part = put(root, "part", id=pid)
        count = 2 if tr["kind"] in STRINGS or tr["kind"] == "keys" else 1
        slices = defaultdict(lambda: defaultdict(list))
        links = _legato(events[tr["id"]]) if tr["kind"] in STRINGS else {}
        for (staff, lane), segs in _lanes(events[tr["id"]], tr).items():
            for seg in segs:
                a, z = seg[:2]
                for i in range(bisect_right(starts, a)-1, bisect_right(starts, z-1)):
                    slices[i][staff, lane].append(seg)
        prev = None
        for i, b in enumerate(doc["bars"]):
            lo, hi = starts[i:i+2]
            attrs = {"implicit": "yes"} if b["ticks"] * b["den"] != doc["ppq"] * 4 * b["num"] else {}
            m = put(part, "measure", number=i + 1 - is_pickup(doc), **attrs)
            meter = b["num"], b["den"]
            if meter != prev:
                _attributes(m, doc, tr, b, i == 0)
            prev = meter
            _directions(m, doc, tr, i, idx == 1)
            done = False
            for staff in range(1, count+1):
                lanes = sorted(k for st, k in slices[i] if st == staff) or [0]
                for k in lanes:
                    if done:
                        put(put(m, "backup"), "duration", hi-lo)
                    try:
                        _write_voice(m, pid, tr, staff, k, slices[i][staff, k], lo, hi, doc, b, len(lanes) > 1, links)
                    except ValueError as error:
                        raise ValueError(f'{tr["id"]} 第 {i+1} 小节，第 {staff} 谱表 · {error}') from error
                    done = True
            if tr["kind"] in STRINGS:
                _technique_lines(m, events[tr["id"]], lo, hi)
            if i == len(doc["bars"]) - 1:
                put(put(m, "barline", location="right"), "bar-style", "light-heavy")
    ET.indent(root, space="  ")
    with dest.open("xb") as fh:
        ET.ElementTree(root).write(fh, encoding="utf-8", xml_declaration=True)


def _read_pitch(obj, prefix=""):
    if obj is None or obj.findtext(prefix + "step") not in NATURAL:
        raise ValueError("MusicXML 回读 · 缺失或无效的音高")
    return ((1 + int(obj.findtext(prefix + "octave"))) * 12
            + NATURAL[obj.findtext(prefix + "step")] + int(obj.findtext(prefix + "alter", "0")))


def _require(ok, where, what):
    if not ok:
        raise ValueError(f"MusicXML 回读 {where} · {what}")


def _timebase(m, q, div, i, where):
    """Re-express the supported bar-start divisions in exact master ticks.

    Modify only the ephemeral parse tree, never the document on disk.
    """
    attr = m.find("attributes")
    if attr is not None and (units := attr.findall("divisions")):
        _require(len(units) == 1 and m[0] is attr and attr[0] is units[0], where, "时基位置或重复")
        div = int(units[0].text)
        _require(div > 0, where, "时基无效")
        if i:
            attr.remove(units[0])
            if not len(attr):
                m.remove(attr)
        else:
            units[0].text = str(q)
    if div != q:
        for selector in ("note/duration", "backup/duration", "direction/offset"):
            for node in m.findall(selector):
                ticks = Fraction(node.text) * q / div
                _require(ticks.denominator == 1, where, "时基与母稿 tick 不兼容")
                node.text = str(ticks.numerator)
    return div


def _check_note_fields(note, where):
    """Extra instructions may change playback even if pitch and duration match."""
    _require(all(Fraction(note.get(k, "0")) == 0 for k in ("attack", "release"))
             and note.find("grace") is None, where, "不支持额外的 attack、release 或倚音时移")
    _require(not any("time-only" in e.attrib for e in note.iter()), where, "条件播放或延音")
    _require(note.find('.//*[@print-object="no"]') is None, where, "隐藏唱词、延音或奏法")
    for lyric in note.findall("lyric"):
        _require(lyric.get("print-object", note.get("print-lyric", "yes")) == "yes"
                 and lyric.get("number", "1") == "1" and lyric.findtext("syllabic", "single") == "single"
                 and len(lyric.findall("text")) == 1
                 and all(child.tag in {"syllabic", "text", "extend"} for child in lyric),
                 where, "隐藏或额外歌词")
    for path, kind, tags in (("notations", "谱面", {"tied", "slur", "tuplet", "articulations", "technical"}),
                             ("notations/articulations", "断音与重音", {"accent", "staccato", "doit", "falloff"}),
                             ("notations/technical", "击勾弦与弦品",
                              {"string", "fret", "hammer-on", "pull-off", "other-technical", "bend"})):
        for parent in note.findall(path):
            for item in parent:
                _require(item.tag in tags, where, f"{kind} · 额外记号 {item.tag}")
    for path in ("pitch", "unpitched", "rest", "notehead", "type", "chord", "instrument", "cue",
                 "notations/technical", "notations/technical/string", "notations/technical/fret"):
        _require(len(note.findall(path)) <= 1, where, f"重复字段 {path}")
    _require(sum(note.find(k) is not None for k in ("pitch", "unpitched", "rest")) == 1, where,
             "谱音与休止冲突")
    _require(note.find("play") is None and note.find("listen") is None, where, "额外演奏指令")
    if note.find("rest") is not None:
        _require(all(x.tag in {"rest", "duration", "voice", "type", "dot", "staff",
                               "time-modification", "notations"} for x in note)
                 and all(x.tag == "tuplet" for x in note.findall("notations/*")), where, "休止上的额外音或奏法")


def _read_attributes(m, doc, tr, i, where):
    # bt/1 uses one time base, key, tuning and transposition throughout.
    # Only a new meter is emitted after the initial attributes block.
    b = doc["bars"][i]
    expected = (b["num"], b["den"])
    prev = doc["bars"][i-1]
    changed = i == 0 or expected != (prev["num"], prev["den"])
    attrs = m.findall("attributes")
    _require(len(attrs) == int(changed) and (not attrs or m[0] is attrs[0]),
             where, "多余或遗漏的小节属性（时基、移调、拍号）")
    if not attrs:
        return
    attr = attrs[0]
    _require(attr.find('.//*[@print-object="no"]') is None, where, "隐藏谱表或谱号")
    meter = attr.find("time")
    _require(meter is not None and not meter.attrib and [p.tag for p in meter] == ["beats", "beat-type"]
             and (int(meter[0].text), int(meter[1].text)) == expected, where, "拍号")
    if i:
        _require(len(attr) == 1, where, "不支持中途改变时基、移调、调弦或谱号")
        return
    kind = tr["kind"]
    signs = {"guitar": ["G", "TAB"], "bass": ["F", "TAB"], "keys": ["G", "F"],
             "drums": ["percussion"], "voice": ["G"]}[kind]
    fields = ["divisions", "key", "time"] + (["staves"] if len(signs) > 1 else []) + ["clef"] * len(signs)
    if kind in STRINGS:
        fields += ["staff-details", "transpose"]
    _require([p.tag for p in attr] == fields, where, "初始属性或谱表配置")
    _require(int(attr.findtext("divisions")) == doc["ppq"], where, "时基")
    _require(int(attr.findtext("key/fifths")) == (0 if kind == "drums" else doc["key"]), where, "调号")
    lines = {"F": "4", "G": "2", "percussion": "2", "TAB": "5"}
    _require(all([x.tag for x in clef] == ["sign", "line"] for clef in attr.findall("clef")),
             where, "谱号八度或其他额外属性")
    _require(int(attr.findtext("staves", "1")) == len(signs) and
             [(c.get("number"), c.findtext("sign"), c.findtext("line")) for c in attr.findall("clef")] ==
             [(str(j), sign, lines[sign]) for j, sign in enumerate(signs, 1)], where, "谱表或谱号")
    if kind in STRINGS:
        trans = attr.find("transpose")
        _require(trans.get("number") == "1" and [(x.tag, x.text) for x in trans] ==
                 [("diatonic", "0"), ("chromatic", "0"), ("octave-change", "-1")], where, "实音移调及谱表")
        tab = attr.find("staff-details")
        tunings = [(int(t.get("line")), _read_pitch(t, "tuning-")) for t in tab.findall("staff-tuning")]
        _require(tab.get("number") == "2" and int(tab.findtext("staff-lines")) == len(tr["tuning"]) and
                 sorted(tunings) == list(enumerate(tr["tuning"], 1)), where, "TAB 调弦与线号")


def _read_directions(m, doc, tr, i, top, events, lo, hi, where):
    """Read printed tempo independently of playback and check the spans of visible technique marks."""
    b = doc["bars"][i]
    change = top and (not i or b["bpm"] != doc["bars"][i-1]["bpm"])
    printed, sounded, labels, hints = [], [], [], []
    for d in m.findall("direction"):
        offset = int(d.findtext("offset", "0"))
        _require(d.get("placement") == "above" and d.get("print-object", "yes") == "yes"
                 and d.findtext("staff", "1") == "1" and len(d.findall("offset")) <= 1
                 and 0 <= offset <= hi - lo and d.find('.//*[@print-object="no"]') is None,
                 where, "速度或奏法位置与可见性")
        for sound in d.findall("sound"):
            _require(set(sound.attrib) == {"tempo"} and not len(sound), where, "额外播放指令")
            sounded.append((offset, float(sound.get("tempo"))))
        words, dashes = [], []
        for item in d.findall("direction-type/*"):
            if item.tag == "metronome":
                _require([p.tag for p in item] == ["beat-unit", "per-minute"] and
                         item.findtext("beat-unit") == "quarter", where, "印刷速度单位")
                printed.append((offset, float(item.findtext("per-minute"))))
            elif item.tag == "rehearsal":
                labels.append((offset, item.text))
            elif item.tag == "words":
                words.append(item.text)
            elif item.tag == "dashes":
                _require(item.get("number") == "1", where, "闷音延续线")
                dashes.append(item.get("type"))
            else:
                raise ValueError(f"MusicXML 回读 {where} · 不支持的指令 {item.tag}")
        if words or dashes:
            _require(len(words) <= 1 and len(dashes) <= 1 and d.findtext("staff") == "1", where, "奏法标注")
            hints.append((offset, words[0] if words else "", dashes[0] if dashes else None))
    tempo = [(0, b["bpm"])] if change else []
    _require(printed == tempo and sounded == tempo, where, "印刷或播放速度")
    mark = _bar_label(doc, i)
    _require(labels == ([(0, mark)] if top and mark else []), where, "段落或弱起标记")
    expected = []
    if tr["kind"] in STRINGS:
        if not i:
            expected.append((0, " ".join(map(note_name, tr["tuning"])), None))
        expected.extend(_technique_plan(m, events, lo, hi))
    _require(hints == expected, where, "调弦、闷音或其他奏法的可见文字及位置")


def _read_rhythm(node, q, offset, length, chord, start, where):
    """Validate one chord member or rest. Group spans must fill a binary interval."""
    marks = [(p.get("type"), p.get("number")) for p in node.findall("notations/tuplet")]
    tm = node.find("time-modification")
    if node.find('rest[@measure="yes"]') is None:
        ordinal = TYPES.index(node.findtext("type"))
        value = Fraction(4 * q, 1 << ordinal)
        dots = len(node.findall("dot"))
        if dots:
            value *= Fraction(3, 2)
        if tm is not None:
            _require(len(node.findall("time-modification")) == 1 and
                     [(x.tag, x.text) for x in tm] == [("actual-notes", "3"), ("normal-notes", "2")],
                     where, "三连音比例")
            value *= Fraction(2, 3)
        _require(dots <= 1 and value == length, where, "谱面符值或连音组与时值不符")
    else:
        _require(tm is None, where, "全小节休止的连音记号")
    if chord:
        _require(not marks, where, "和弦重复标记三连音")
        return start
    expected = []
    if tm is not None:
        if start is None:
            start = offset
            expected.append(("start", "1"))
        span = offset + length - start
        units, remainder = divmod(8 * q, span)
        if not remainder and units & (units - 1) == 0:
            expected.append(("stop", "1"))
            start = None
    else:
        _require(start is None, where, "三连音组中断")
    _require(marks == expected, where, f"拍位 {offset} 三连音组范围")
    return start


def verify_xml(doc, path, track_id=None):
    """Decode score times, ties, pitches, techniques and TAB using only on-disk XML."""
    root = ET.parse(path).getroot()
    _require(root.tag == "score-partwise" and root.get("version") == "4.0", path, "MusicXML 版本或根元素")
    tracks = [t for t in doc["tracks"] if track_id is None or t["id"] == track_id]
    parts = root.findall("part")
    headers = root.findall("./part-list/score-part")
    _require(len(parts) == len(tracks) == len(headers) > 0, path, "分谱数")
    starts = starts_of(doc)
    meta = {x.get("name"): x.text for x in root.findall(".//miscellaneous-field")}
    stats = dict(events=0, targets=0, notes=0, tab_cues=0, tied=0, lyrics=0, bends=0,
                 keyboard={"L": 0, "R": 0}, staccato=0, legato=0, drum_attacks=0)
    for index, (tr, part, header) in enumerate(zip(tracks, parts, headers)):
        kind = tr["kind"]
        name = tr["id"]
        pid = f"P{index+1}"
        _require(part.get("id") == header.get("id") == pid, name, "分部与乐器表绑定")
        _require(header.findtext("part-name") == tr["name"], name, "轨名")
        drums = {item.get("id"): int(item.findtext("midi-unpitched")) - 1
                 for item in header.findall("midi-instrument") if item.find("midi-unpitched") is not None}
        master = {e["id"]: e for e in doc["events"] if e["track"] == name}
        for e in master.values():
            _check_targets(e, kind)
        expected_drums = {f'{pid}-I{e["n"]}': e["n"] for e in master.values()} if kind == "drums" else {}
        instruments = set(expected_drums) if kind == "drums" else {pid + "-I0"}
        for tag in ("score-instrument", "midi-instrument"):
            items = header.findall(tag)
            _require(len(items) == len(instruments) and {p.get("id") for p in items} == instruments,
                     name, "乐器编号")
        channel = 10 if kind == "drums" else 1 + index % 15 + int(index % 15 >= 9)
        fields = ["midi-channel", "midi-program"] + (["midi-unpitched"] if kind == "drums" else [])
        _require(all([x.tag for x in ins] == fields for ins in header.findall("midi-instrument")),
                 name, "额外 MIDI 音量、音色或通道指令")
        _require(drums == expected_drums and all(int(p.findtext("midi-program")) == tr["program"]+1
                 and int(p.findtext("midi-channel")) == channel for p in header.findall("midi-instrument")),
                 name, "鼓件映射、音色或通道")
        links = _legato(master.values()) if kind in STRINGS else {}
        segments = defaultdict(list)
        ms = part.findall("measure")
        _require(len(ms) == len(doc["bars"]), name, "小节数")
        dual = kind in STRINGS or kind == "keys"
        divisions = doc["ppq"]
        for i, (m, b) in enumerate(zip(ms, doc["bars"])):
            where = f"{name} / {i+1}"
            lo, hi = starts[i:i+2]
            partial = b["ticks"] * b["den"] != doc["ppq"] * 4 * b["num"]
            _require(m.get("number") == str(i+1-is_pickup(doc)) and
                     m.get("implicit", "no") == ("yes" if partial else "no"), where, "小节编号或弱起")
            divisions = _timebase(m, doc["ppq"], divisions, i, where)
            if divisions != doc["ppq"]:
                where += f"（时基 {divisions}）"
            _read_attributes(m, doc, tr, i, where)
            _read_directions(m, doc, tr, i, not index, master.values(), lo, hi, where)
            pos = prev = lo
            voices = set()
            current = tuplet = anchor = None
            for node in m:
                if node.tag in ("attributes", "direction"):
                    _require(not voices, where, "小节属性与指令应位于小节起点")
                    continue
                if node.tag == "barline":
                    _require(node is m[-1] and [p.tag for p in node] == ["bar-style"], where, "反复或小节线")
                    continue
                if node.tag == "backup":
                    _require(pos == hi and tuplet is None, where, "声部时值总和或三连音未闭合")
                    pos -= int(node.findtext("duration"))
                    _require(pos == lo, where, "回到小节线")
                    current = anchor = None
                    continue
                # Every exported lane covers the entire measure with explicit rests.
                # A forward, grace or timing override cannot be silently skipped.
                _require(node.tag == "note", where, f"不支持的时间或播放指令 {node.tag}")
                _check_note_fields(node, where)
                _require(len(node.findall("duration")) == len(node.findall("voice")) == 1
                         and len(node.findall("staff")) == int(dual), where, "缺少或重复的时值、声部或谱表")
                length = int(node.findtext("duration"))
                s = int(node.findtext("staff", "1"))
                voice = int(node.findtext("voice"))
                _require(node.findtext("voice") == str(voice), where, "声部标识不是规范编号")
                _require(1 <= s <= 1 + dual and (voice-1)//4 == s-1 and (not dual or node.find("staff") is not None),
                         where, "声部、谱表或键盘分手")
                if current is None:
                    _require(voice not in voices, where, "键盘分手或声部重叠" if kind == "keys" else "同一声部重复或重叠")
                    voices.add(voice)
                    current = voice
                _require(current == voice, where, "声部内换轨或键盘分手")
                chord = node.find("chord") is not None
                rest = node.find("rest") is not None
                if chord:
                    _require(not rest and anchor == length, where, "和弦缺少同时值的首音")
                else:
                    prev = pos
                    pos += length
                    anchor = None if rest else length
                _require(0 < length and pos <= hi, where, "时值或小节越界")
                tuplet = _read_rhythm(node, doc["ppq"], prev-lo, length, chord, tuplet, where)
                if rest:
                    _require(node.find('rest[@measure="yes"]') is None or (not partial and length == hi-lo),
                             where, "不完整小节须明确休止时值")
                    continue
                token, staff, tick = node.get("id", "").split("_")
                eid = bytes.fromhex(token[1:]).decode()
                _require(token.startswith("E") and int(staff) == s and int(tick) == prev and eid in master,
                         where, "来源、谱表或起音")
                _require(node.get("print-object", "yes") == "yes", eid, "隐藏音符")
                if kind == "keys":
                    _require(s == _key_staff(master[eid]) and (int(node.findtext("voice"))-1)//4 == s-1,
                             eid, "键盘分手或声部")
                tab = kind in STRINGS and s == 2
                if kind == "drums":
                    ins = node.find("instrument")
                    _require(ins is not None and ins.get("id") in drums, eid, "鼓件编号")
                    n = drums[ins.get("id")]
                    foot = n in (35, 36, 44)
                    _require((voice % 2 == 0) == foot and node.findtext("stem") == ("down" if foot else "up"),
                             eid, "鼓件手脚声部或符干")
                    step, octave = DRUMS.get(n, ("E", 5))
                    _require(node.findtext("unpitched/display-step") == step and
                             node.findtext("unpitched/display-octave") == str(octave), eid, "鼓件谱位")
                else:
                    _require(node.find("instrument") is None, eid, "额外乐器切换")
                    n = _read_pitch(node.find("pitch")) - (12 if kind in STRINGS and not tab else 0)
                _require((node.find("cue") is not None) == tab and
                         (not tab or float(node.get("dynamics", "-1")) == 0), eid, "TAB 重复发声")
                _require(tab or float(node.get("dynamics", "-1")) == round(100 * master[eid]["v"] / 90, 4),
                         eid, "音符力度")
                segments[eid, tab].append((prev, prev + length, n, node))
            _require(pos == hi and tuplet is None, where, "小节时值总和或三连音未闭合")
            _require({(v-1)//4+1 for v in voices} == ({1, 2} if dual else {1}), where, "谱表缺失")
        for eid, e in master.items():
            stats["events"] += 1
            if kind == "keys":
                stats["keyboard"]["L" if _key_staff(e) == 2 else "R"] += 1
            if kind == "drums":
                stats["drum_attacks"] += 1
            if e.get("bend"):
                _require(json.loads(meta.get(f"bend/{eid}", "null")) == e["bend"], eid, "推弦曲线")
            for tab in ([False, True] if kind in STRINGS else [False]):
                observed = segments[eid, tab]
                _require(observed, eid, "缺少谱音")
                voice = int(observed[0][3].findtext("voice"))
                k = 0
                for a, z, n in targets(e):
                    if not tab:
                        stats["targets"] += 1
                    pos = a
                    while pos < z:
                        _require(k < len(observed), eid, "持续不足")
                        x, y, pitch_value, node = observed[k]
                        _require(x == pos < y <= z and n == pitch_value, eid, "音高或起止")
                        _require(int(node.findtext("voice")) == voice, eid, "延音或连音换声部")
                        ties = (["stop"] if x > a else []) + (["start"] if y < z else [])
                        _require([p.get("type") for p in node.findall("notations/tied")] == ties and
                                 [p.get("type") for p in node.findall("tie")] == ([] if tab else ties), eid, "延音")
                        lyric = node.findtext("lyric/text")
                        _require(lyric == ((e.get("lyric") or None) if not k and not tab else None), eid, "字头")
                        _require(len(node.findall("lyric")) == int(bool(lyric)) and
                                 len(node.findall("lyric/extend")) == int(bool(lyric) and y < e["t"] + e["d"]),
                                 eid, "歌词延长")
                        slurs = [(p.get("type"), p.get("number")) for p in node.findall("notations/slur")]
                        edges = []
                        if len(e.get("targets", [])) > 1:
                            if not k:
                                edges.append(("start", str(voice)))
                            if y == e["t"] + e["d"]:
                                edges.append(("stop", str(voice)))
                        _require(slurs == edges, eid, "一字多音连线")
                        last = y == e["t"] + e["d"]
                        for tag, expected in [("doit", last and e.get("slide") == "up"),
                                              ("falloff", last and e.get("slide") == "down"),
                                              ("accent", not k and bool(e.get("accent"))),
                                              ("staccato", not k and bool(e.get("staccato")))]:
                            _require(len(node.findall("notations/articulations/" + tag)) ==
                                     int(not tab and expected), eid, "断音" if tag == "staccato" else tag)
                        bends = node.findall("notations/technical/bend")
                        steps = _bend_steps(e) if tab and not k else []
                        _require(len(bends) == len(steps), eid, "推弦段数")
                        for bend, (action, value) in zip(bends, steps):
                            _require([c.tag for c in bend] == ["bend-alter"] + ([action] if action else [])
                                     and not bend.attrib and not any(c.attrib or len(c) for c in bend)
                                     and float(bend.findtext("bend-alter") or "nan") == value,
                                     eid, "推弦音程、预推或回落")
                        mute = [p.text for p in node.findall("notations/technical/other-technical")]
                        _require(mute == (["P.M."] if not k and not tab and e.get("palmMute") else []), eid, "闷音")
                        if tab:
                            stats["tab_cues"] += 1
                            tech = node.find("notations/technical")
                            _require(tech is not None and (int(tech.findtext("string")), int(tech.findtext("fret"))) ==
                                     (e["string"], e["fret"]) and
                                     tr["tuning"][-e["string"]] + e["fret"] == pitch_value, eid, "弦品与实音")
                            marks = [(p.tag, p.get("type"), p.get("number"), p.text or "") for p in tech
                                     if p.tag in ("hammer-on", "pull-off")]
                            expected = [(mark, edge, str(e["string"]), mark[0].upper() if edge == "start" else "")
                                        for mark, edge in links.get(eid, ())
                                        if (x == e["t"] if edge == "stop" else y == e["t"]+e["d"])]
                            _require(marks == expected, eid, "击勾弦")
                            stats["legato"] += sum(edge == "start" for _, edge, _, _ in marks)
                            stats["bends"] += int(bool(steps))
                        else:
                            stats["notes"] += 1
                            stats["tied"] += int("stop" in ties)
                            stats["lyrics"] += int(bool(lyric))
                            stats["staccato"] += len(node.findall("notations/articulations/staccato"))
                            if kind == "drums":
                                head = node.find("notehead")
                                shape = "circle-x" if n == 46 else ("x" if n in CYMBALS else "normal")
                                _require(head is not None and head.text == shape and head.get("parentheses") ==
                                         ("yes" if e.get("ghost") else "no"), eid, "鼓件符头或轻击括号")
                            if kind != "drums":
                                _require((node.findtext("notehead") == "x") == bool(e.get("dead")), eid, "死音")
                        pos = y
                        k += 1
                _require(k == len(observed), eid, "多余谱音")
    return stats

