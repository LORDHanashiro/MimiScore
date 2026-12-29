"""Read-only bt/1 comparison and rehearsal checks. No audio judgments or edits."""
from collections import defaultdict
from itertools import groupby, zip_longest
import math

from .model import Clock, release_tick, validate


def _at(clock, ident, track=None, t=None):
    return dict(id=ident, track=track, t=t, pos=clock.pos(t) if t is not None else None,
                seconds=clock.sec(t) if t is not None else None)


def _seconds(row, name):
    value = row.get(name, 0)
    if not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError(f"{row['id']} {name} 须为非负秒数")
    return value


def _check(doc):
    """Heuristics require a musician's review. Durations use gated sounding time."""
    summary = validate(doc)
    clock = Clock(doc)
    tracks = {t["id"]: t for t in doc["tracks"]}
    events = {e["id"]: e for e in doc["events"]}
    findings = []

    def flag(code, e, message, **details):
        findings.append(dict(_at(clock, e["id"], e["track"], e["t"]),
                             code=code, severity="review", message=message, **details))

    def release(e):
        return clock.sec(release_tick(e,tracks[e['track']]['kind']))

    for ident, _, gap in summary["shiftWarnings"]:
        flag("shift", events[ident], "同弦相隔至少四品，余量不超过 50 毫秒，试弹换把。", gapMs=gap)
    players = defaultdict(list)
    for e in events.values():
        tr = tracks[e["track"]]
        player = tr.get("player", tr["id"])
        if not isinstance(player, str) or not player:
            raise ValueError(f"{tr['id']} player 须为非空名称")
        players[player].append(e)
    for rows in players.values():
        previous = None
        held = {}
        last_vocal = None
        phrase_start = None
        for tick, group in groupby(sorted(rows, key=lambda e: (e["t"], e["id"])), key=lambda e: e["t"]):
            now = clock.sec(tick)
            hits = []
            keys = defaultdict(list)
            for e in group:
                tr = tracks[e["track"]]
                kind = tr["kind"]
                required = _seconds(tr, "switchSeconds")
                if previous and previous["track"] != tr["id"]:
                    prior = tracks[previous["track"]]
                    delay = max(required, _seconds(prior, "switchSeconds"))
                    gap = now - release(previous)
                    if delay and gap < delay - 1e-9:
                        flag("switch", e, "同一乐手的换轨时间不足。", previous=previous["id"],
                             available=gap, required=delay)
                if previous is None or release(e) >= release(previous):
                    previous = e
                if kind == "voice":
                    _seconds(e, "breathAfter")
                    if last_vocal is not None:
                        gap = now - release(last_vocal)
                        breath = _seconds(last_vocal, "breathAfter")
                        if gap < -1e-9:
                            flag("voice-overlap", e, "同一歌手的发音重叠，核叠录或增补。", previous=last_vocal["id"])
                        elif gap < breath - 1e-9:
                            flag("breath", e, "预留气口不足。", previous=last_vocal["id"],
                                 available=gap, required=breath)
                        if gap >= 0.20:
                            phrase_start = None
                    if phrase_start is None:
                        phrase_start = now
                    if release(e) - phrase_start >= 12:
                        flag("long-phrase", e, "已连续唱至少 12 秒且无 200 毫秒气口，核换气位置。")
                        phrase_start = release(e)
                    if last_vocal is None or release(e) >= release(last_vocal):
                        last_vocal = e
                elif kind == "keys" and e.get('hand'):
                    keys[e['hand']].append(e)
                elif kind == "drums":
                    hits.append(e)
                elif kind in ("guitar", "bass"):
                    hand = held.setdefault(kind, {})
                    hand_keys = [s for s, old in hand.items() if release(old) <= now + 1e-9]
                    for s in hand_keys:
                        del hand[s]
                    if e["string"] in hand:
                        flag("string-overlap", e, "同一乐手的两轨占用同一根弦。", previous=hand[e["string"]]["id"])
                    hand[e["string"]] = e
                    fretted = [x["fret"] for x in hand.values() if x["fret"]]
                    if len(fretted) > 1 and max(fretted) - min(fretted) > 5:
                        flag("stretch", e, "同时按弦超过五品跨度，核指法。", frets=sorted(fretted))
            for hand_name,chord in keys.items():
                pitches=sorted({e['n'] for e in chord})
                if len(pitches)>5 or pitches[-1]-pitches[0]>12:
                    flag("keyboard-reach",chord[0],"单手同拍超五键或超八度，核滚奏、踏板、分手与手型。",
                         hand=hand_name,pitches=pitches)
            if hits:
                # GM bass drums and pedal hi-hat normally use the feet.
                feet = sum(h["n"] in (35, 36, 44) for h in hits)
                for limb, count in [("hands", len(hits) - feet), ("feet", feet)]:
                    if count > 2:
                        flag("drum-" + limb, hits[0], "同一时刻超过两只手或两只脚，核鼓件及分工。",
                             hits=[h["id"] for h in hits], count=count)
    return findings


def issues(doc: dict) -> list:
    """One player per track unless track.player is shared. Optional switchSeconds
    (track) and breathAfter (vocal event) are explicit minimum gaps in seconds.
    'review' flags are prompts to rehearse, never evidence of a transcription error.
    """
    try:
        return _check(doc)
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, ArithmeticError) as exc:
        return [dict(code="invalid", severity="error", message=str(exc))]


def compare(reference: dict, candidate: dict) -> dict:
    """Compare all fields, not just changed sections. IDs must persist across edits.

    Positions refer to the reference, except for additions. List order of events
    is irrelevant. Tracks retain their order because this can affect rendering.
    A clean comparison says nothing about the accuracy of the supplied reference.
    """
    validate(reference)
    clock = Clock(reference)
    flags = issues(candidate)
    invalid = any(x["severity"] == "error" for x in flags)
    result = dict(ok=False, differences=[], issues=flags)
    if not isinstance(candidate, dict):
        return result
    other = clock if invalid else Clock(candidate)
    diffs = result["differences"]

    def change(where, field, before, after, code="changed"):
        diffs.append(dict(where, field=field, code=code, expected=before, actual=after))

    def fields(where, a, b, exclude=()):
        if a is None or b is None:
            code = "removed" if b is None else "added"
            change(where, code, a, b, code)
            return
        for key in sorted((a.keys() | b.keys()).difference(exclude)):
            if key not in a or key not in b or a[key] != b[key]:
                kind = "added" if key not in a else "removed" if key not in b else "changed"
                change(where, key, a.get(key), b.get(key), kind)

    root = _at(clock, "score")
    fields(root, reference, candidate, ("events", "bars", "tracks"))
    if candidate.get("schema") != reference["schema"]:
        return result
    if not all(isinstance(candidate.get(key), list) and
               all(isinstance(row, dict) for row in candidate[key]) for key in ("events", "tracks", "bars")):
        return result
    for i, (a, b) in enumerate(zip_longest(reference["bars"], candidate["bars"])):
        timeline = clock if a is not None else other
        at = timeline.t[i] if i < len(timeline.b) else None
        fields(_at(timeline, f"bar-{i+1}", t=at), a, b)
    for group in ("tracks", "events"):
        left = {row["id"]: row for row in reference[group]}
        right = {}
        for index, row in enumerate(candidate[group]):
            ident = row.get("id")
            if not isinstance(ident, str) or not ident or ident in right:
                change(root, f"{group}[{index}].id", "unique ID", ident, "invalid")
                continue
            right[ident] = row
        if group == "tracks" and left.keys() == right.keys() and list(left) != list(right):
            change(root, "trackOrder", list(left), list(right))
        for ident in sorted(left.keys() | right.keys()):
            a, b = left.get(ident), right.get(ident)
            e = a or b
            t = e.get("t")
            at = _at(clock if a else other, ident, e.get("track", ident), t if isinstance(t, int) else None)
            if group == "events":
                at["source"] = e.get("source")
            fields(at, a, b)
    result["ok"] = not (diffs or invalid)
    return result
