"""Files for a DAW and for the band: a tempo map, the chords as MIDI, and a chord chart.

The tempo map follows the song's real beats, so a DAW's bar lines land on the song's bars
when the stems are placed at the start of the session (time 0).
"""
import struct

import numpy as np

PPQ = 480
NOTES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
FLAT_NAMES = {"Db": 1, "Eb": 3, "Gb": 6, "Ab": 8, "Bb": 10, "C#": 1, "D#": 3, "F#": 6, "G#": 8, "A#": 10}
DEGREES = ["1", "b2", "2", "b3", "3", "4", "#4", "5", "b6", "6", "b7", "7"]


def _vlq(n):
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    return bytes(reversed(out))


def _track(events):
    """events: (tick, bytes) sorted by tick -> an MTrk chunk."""
    data, last = b"", 0
    for tick, ev in sorted(events, key=lambda e: e[0]):
        data += _vlq(int(tick) - last) + ev
        last = int(tick)
    data += _vlq(0) + b"\xff\x2f\x00"
    return b"MTrk" + struct.pack(">I", len(data)) + data


def _smf(tracks):
    return b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), PPQ) + b"".join(tracks)


def beat_grid(beats, downbeats):
    """Beat times starting at 0 (the lead-in before the first beat is cut into whole beats), plus the
    number of beats in the first, shorter bar."""
    beats = np.asarray(beats, float)
    if len(beats) < 2:
        return None, 0
    step = float(np.median(np.diff(beats)))
    lead = []
    if beats[0] > 0.05:
        n = max(1, int(round(beats[0] / step)))
        lead = list(np.linspace(0, beats[0], n, endpoint=False))
    grid = np.concatenate([lead, beats])
    first_db = float(downbeats[0]) if len(downbeats) else float(beats[0])
    pickup = int(np.searchsorted(grid, first_db - 1e-3))     # beats before the first downbeat
    return grid, pickup


def time_to_tick(t, grid):
    """Seconds -> ticks, following the beat grid (straight line past its ends)."""
    i = int(np.clip(np.searchsorted(grid, t, side="right") - 1, 0, len(grid) - 2))
    span = grid[i + 1] - grid[i]
    return int(round((i + (t - grid[i]) / span) * PPQ))


def tempo_map(beats, downbeats, meter=4, name="Tempo map"):
    grid, pickup = beat_grid(beats, downbeats)
    if grid is None:
        return None
    ev = [(0, b"\xff\x03" + _vlq(len(name)) + name.encode())]
    num = pickup if 0 < pickup < meter else meter
    ev.append((0, b"\xff\x58\x04" + bytes([num, 2, 24, 8])))
    if num != meter:
        ev.append((pickup * PPQ, b"\xff\x58\x04" + bytes([meter, 2, 24, 8])))
    last = None
    for i in range(len(grid) - 1):
        us = int(round((grid[i + 1] - grid[i]) * 1e6))
        us = max(200000, min(2000000, us))                      # 30 to 300 BPM
        if us != last:
            ev.append((i * PPQ, b"\xff\x51\x03" + us.to_bytes(3, "big")))
            last = us
    # a click note on every beat, accent on the bar, so the map can also be heard
    for i in range(len(grid)):
        accent = (i - pickup) % meter == 0
        note = 76 if accent else 77
        ev.append((i * PPQ, bytes([0x99, note, 110 if accent else 80])))
        ev.append((i * PPQ + PPQ // 4, bytes([0x89, note, 0])))
    return _smf([_track(ev)])


def parse_chord(name):
    if not name or name == "N":
        return None
    root = name[:2] if len(name) > 1 and name[1] in "#b" else name[:1]
    r = FLAT_NAMES.get(root, NOTES.index(root) if root in NOTES else None)
    if r is None:
        return None
    return r, name[len(root):].startswith("m")


def chords_midi(chords, beats, downbeats, meter=4):
    grid, pickup = beat_grid(beats, downbeats)
    if grid is None or not chords:
        return None
    name = "Chords"
    ev = [(0, b"\xff\x03" + _vlq(len(name)) + name.encode())]
    for start, end, ch in chords:
        p = parse_chord(ch)
        if not p:
            continue
        root, minor = p
        a, b = time_to_tick(start, grid), time_to_tick(end, grid)
        if b - a < PPQ // 4:
            continue
        lab = ch.encode()
        ev.append((a, b"\xff\x01" + _vlq(len(lab)) + lab))     # the chord name as a marker in the DAW
        for iv in (0, 3 if minor else 4, 7):
            n = 48 + root + iv
            ev.append((a, bytes([0x90, n, 90])))
            ev.append((b - 1, bytes([0x80, n, 0])))
        ev.append((a, bytes([0x90, 36 + root, 100])))            # bass note
        ev.append((b - 1, bytes([0x80, 36 + root, 0])))
    tm = tempo_map(beats, downbeats, meter, "Tempo map")
    # format 1: track 1 = tempo, track 2 = chords (DAWs read the tempo from the first track)
    tempo_track = tm[14:] if tm else b""
    return b"MThd" + struct.pack(">IHHH", 6, 1, 2, PPQ) + tempo_track + _track(ev)


def number(ch, key):
    """A chord as a Nashville number in the song's key: Db in Ab major -> 4."""
    p, k = parse_chord(ch), parse_chord((key or "").split(" ")[0])
    if not p or not k:
        return ch
    deg = DEGREES[(p[0] - k[0]) % 12]
    return deg + ("m" if p[1] else "")


def chord_chart(title, key, bpm, meter, beats, downbeats, chords, sections, numbers=False):
    """A bar-by-bar chart: one cell per bar, the chord on each beat where it changes."""
    beats = np.asarray(beats, float)
    db = [float(x) for x in downbeats]
    if len(db) < 2 or not chords:
        return ""

    def at(t):
        for s, e, c in chords:
            if s <= t + 0.05 < e:
                return c
        return "N"

    lab = (lambda c: number(c, key)) if numbers else (lambda c: c)
    head = f"{title}\nKey {key or '?'} | {round(bpm)} BPM | {meter}/4" + (" | Nashville numbers" if numbers else "")
    lines = [head, ""]
    secs = sections or [{"name": "Song", "start": 0.0, "end": 1e9}]
    prev = None
    for sec in secs:
        bars = [i for i, t in enumerate(db) if sec["start"] - 0.05 <= t < sec["end"] - 0.05]
        if not bars:
            continue
        lines.append(f"[{sec['name']}]")
        prev = None                               # name the chord again at the start of each section
        cells = []
        for i in bars:
            end = db[i + 1] if i + 1 < len(db) else db[i] + (db[i] - db[i - 1])
            inbar = [b for b in beats if db[i] - 0.05 <= b < end - 0.05] or [db[i]]
            marks = []
            for b in inbar:
                c = at(b)
                marks.append("." if c == prev else ("-" if c == "N" else lab(c)))
                prev = c
            cells.append(" ".join(marks))
        for j in range(0, len(cells), 4):
            lines.append("| " + " | ".join(cells[j:j + 4]) + " |")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
