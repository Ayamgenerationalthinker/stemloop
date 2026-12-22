"""Studio pack: the tempo map lands on the song's beats, chords MIDI, chord charts, the zip."""
import io
import sys
import zipfile

sys.path.insert(0, ".")
import numpy as np
import pytest

mido = pytest.importorskip("mido")
from pipeline import midi


def beat_times(data):
    """Read a MIDI file back and return the time in seconds of every beat tick."""
    f = mido.MidiFile(file=io.BytesIO(data))
    tempos = sorted((t, msg.tempo) for tr in f.tracks for t, msg in _abs(tr) if msg.type == "set_tempo")
    def sec(tick):
        s, last_t, tempo = 0.0, 0, 500000
        for t, tp in tempos:
            if t >= tick:
                break
            s += (t - last_t) / f.ticks_per_beat * tempo / 1e6
            last_t, tempo = t, tp
        return s + (tick - last_t) / f.ticks_per_beat * tempo / 1e6
    return sec, f


def _abs(tr):
    t = 0
    for msg in tr:
        t += msg.time
        yield t, msg


def test_tempo_map_follows_real_beats():
    rng = np.random.default_rng(2)
    # a live band: 92 BPM drifting a little, first beat after 0.7 s of silence, one pickup beat
    beats = np.cumsum(np.r_[0.7, 60 / 92 + rng.normal(0, 0.01, 200)])
    downbeats = beats[1::4]
    data = midi.tempo_map(beats, downbeats, 4)
    sec, f = beat_times(data)
    grid, pickup = midi.beat_grid(beats, downbeats)
    assert pickup == 2                                    # one lead-in beat for the silence + the pickup beat
    for i, b in enumerate(grid[:150]):
        assert abs(sec(i * f.ticks_per_beat) - b) < 0.002   # within 2 ms of the real beat
    # the bar lines: after the short first bar, every 4 beats is a downbeat
    sigs = [(t, m.numerator) for tr in f.tracks for t, m in _abs(tr) if m.type == "time_signature"]
    assert sigs[0] == (0, 2) and sigs[1] == (2 * f.ticks_per_beat, 4)
    assert abs(sec(pickup * f.ticks_per_beat) - downbeats[0]) < 0.002


def test_chords_midi_and_charts():
    beats = np.arange(0, 32, 0.5)
    downbeats = beats[::4]
    chords = [[0, 4, "Db"], [4, 6, "Ab"], [6, 8, "Bbm"], [8, 16, "Gb"]]
    data = midi.chords_midi(chords, beats, downbeats, 4)
    f = mido.MidiFile(file=io.BytesIO(data))
    assert len(f.tracks) == 2
    marks = [m.text for m in f.tracks[1] if m.type == "text"]
    assert marks == ["Db", "Ab", "Bbm", "Gb"]
    notes = sorted({m.note % 12 for m in f.tracks[1] if m.type == "note_on" and m.velocity})
    assert set(notes) >= {1, 5, 8}                      # Db major: Db F Ab

    assert midi.number("Gb", "Db major") == "4" and midi.number("Bbm", "Db major") == "6m"
    assert midi.number("Ab", "Db major") == "5" and midi.number("Cb", "Db major") == "Cb"
    sections = [{"name": "Verse", "start": 0, "end": 8}, {"name": "Chorus", "start": 8, "end": 32}]
    chart = midi.chord_chart("Song", "Db major", 120, 4, beats, downbeats, chords, sections)
    assert "[Verse]\n| Db . . . | . . . . | Ab . . . | Bbm . . . |" in chart
    assert "[Chorus]\n| Gb . . . |" in chart
    nums = midi.chord_chart("Song", "Db major", 120, 4, beats, downbeats, chords, sections, numbers=True)
    assert "| 1 . . . | . . . . | 5 . . . | 6m . . . |" in nums and "Nashville" in nums


def test_studio_pack_zip(tmp_path):
    import subprocess
    from fastapi.testclient import TestClient
    from backend.accounts import Accounts
    from backend.webapp import create_app
    jid = "0123456789abcdef0123456789abcdef"
    out = tmp_path / "jobs" / jid / "out" / "stems"
    out.mkdir(parents=True)
    for n in ("vocals", "drums", "bass", "other", "instrumental"):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=2", str(out / f"{n}.flac")], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=2", str(out / f"{n}.mp3")], check=True)
    files = {}
    for n in ("vocals", "drums", "bass", "other", "instrumental"):
        files[f"stem_{n}"], files[f"stem_{n}_mp3"] = f"stems/{n}.flac", f"stems/{n}.mp3"
    beats = list(np.arange(0, 30, 0.5))
    store = {jid: {"status": "done", "filename": "Woye Ohene.mp3", "tier": "full", "report": {
        "files": files, "bpm": 120, "key": "Db major", "meter": 4, "beats": beats, "downbeats": beats[::4],
        "chords": [[0, 8, "Db"], [8, 16, "Gb"]], "sections": [{"name": "Verse", "start": 0, "end": 30}]}}}
    c = TestClient(create_app(tmp_path, store, spawn=lambda j: None, accounts=Accounts({})))
    r = c.get(f"/files/{jid}/all.zip?format=flac")
    assert r.status_code == 200 and "studio%20pack" in r.headers["content-disposition"]
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert "Woye Ohene - Drums (120 BPM - Db major).flac" in names
    assert {"Woye Ohene - Tempo map.mid", "Woye Ohene - Chords.mid", "Woye Ohene - Chord chart.txt",
            "Woye Ohene - Chord chart (Nashville numbers).txt", "Read me.txt"} <= set(names)
    r = c.get(f"/files/{jid}/all.zip")
    assert "Woye Ohene - Vocals (120 BPM - Db major).mp3" in zipfile.ZipFile(io.BytesIO(r.content)).namelist()
