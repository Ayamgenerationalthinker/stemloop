"""Key changes keep voices natural and every part in time; lead and backing vocals."""
import subprocess
import sys

sys.path.insert(0, ".")
import numpy as np
import pytest
import scipy.signal as S
import soundfile as sf

from backend import render

SR = 44100
pytestmark = pytest.mark.skipif(subprocess.run(["which", "rubberband"], capture_output=True).returncode != 0,
                                reason="needs the rubberband tool")


def voice(f0s, dur=4.0, formants=((700, 80), (1220, 90), (2600, 120))):
    """A sung vowel: pitch moving with vibrato, shaped by fixed formants (what makes a voice a voice)."""
    t = np.arange(int(dur * SR)) / SR
    f0 = np.interp(t, np.linspace(0, dur, len(f0s)), f0s) * (1 + 0.012 * np.sin(2 * np.pi * 5.5 * t))
    ph = np.cumsum(2 * np.pi * f0 / SR)
    src = sum(np.sin(k * ph) / k for k in range(1, 50))
    y = np.zeros_like(src)
    for fc, bw in formants:
        b, a = S.iirpeak(fc / (SR / 2), fc / bw)
        y += S.lfilter(b, a, src)
    y *= np.minimum(1, t * 8) * np.minimum(1, (dur - t) * 8)
    return (y / np.abs(y).max() * 0.5).astype(np.float32)


def distance_db(truth, y):
    """How far a result is from a perfect key change, in dB (spectra compared where the sound is)."""
    n = min(len(truth), len(y))
    a, b = truth[int(0.3 * SR):n - int(0.3 * SR)], y[int(0.3 * SR):n - int(0.3 * SR)]
    _, _, A = S.stft(a, SR, nperseg=4096)
    _, _, B = S.stft(b, SR, nperseg=4096)
    A, B = 20 * np.log10(np.abs(A) + 1e-4), 20 * np.log10(np.abs(B) + 1e-4)
    m = A > A.max() - 60
    return float(np.sqrt(np.mean((A[m] - B[m]) ** 2)))


@pytest.mark.parametrize("semis", [3, -5])
def test_voice_stays_natural(tmp_path, semis):
    r = 2 ** (semis / 12)
    src = tmp_path / "v.flac"
    sf.write(src, voice([196, 220, 247, 220]), SR)
    render.stretch(src, tmp_path / "out.flac", semitones=semis, voice=True)
    y, _ = sf.read(tmp_path / "out.flac")
    truth = voice([196 * r, 220 * r, 247 * r, 220 * r])       # same singer (formants), new notes
    chipmunk = voice([196 * r, 220 * r, 247 * r, 220 * r], formants=((700 * r, 80), (1220 * r, 90), (2600 * r, 120)))
    assert distance_db(truth, y) < 3.0                       # close to the singer singing it in the new key
    assert distance_db(truth, y) < distance_db(chipmunk, y)  # and closer to that than to a chipmunk/DJ voice


def test_parts_stay_in_time(tmp_path):
    x = np.zeros(SR * 6, np.float32)
    t = np.arange(int(0.05 * SR)) / SR
    for k in range(1, 6):
        x[k * SR:k * SR + len(t)] += np.sin(2 * np.pi * 440 * t) * np.exp(-t * 60)
    sf.write(tmp_path / "i.flac", np.stack([x, x], 1), SR)
    for semis, speed in ((3, 1.0), (-4, 1.0), (2, 0.8)):
        render.stretch(tmp_path / "i.flac", tmp_path / "o.flac", semitones=semis, speed=speed, voice=True)
        y, _ = sf.read(tmp_path / "o.flac")
        env = np.abs(y.mean(1))
        for k in range(1, 6):
            c = int(k / speed * SR)
            w = env[c - int(0.2 * SR):c + int(0.2 * SR)]
            onset = (np.argmax(w > w.max() * 0.2) + c - int(0.2 * SR)) / SR
            assert abs(onset - k / speed) < 0.005            # within 5 ms of where it belongs


def test_lead_and_backing(tmp_path):
    out = tmp_path / "out"
    (out / "stems").mkdir(parents=True)
    lead = voice([220, 247, 262, 247])
    choir = 0.6 * voice([165, 185, 196, 185], formants=((500, 80), (1500, 90), (2500, 120)))
    sf.write(out / "stems" / "vocals.flac", np.stack([lead + choir] * 2, 1), SR)

    def fake_model(wav, folder):                             # stands in for the karaoke model in tests
        lw, bw = folder / "l.wav", folder / "b.wav"
        sf.write(lw, np.stack([lead] * 2, 1), SR)
        sf.write(bw, np.stack([choir] * 2, 1), SR)
        return lw, bw
    made = render.render_voices(out, {"stem_vocals": "stems/vocals.flac"}, separate=fake_model)
    assert {"stem_lead", "stem_backing", "stem_lead_play", "stem_backing_play", "stem_lead_mp3"} <= set(made)
    a, _ = sf.read(out / made["stem_lead"])
    b, _ = sf.read(out / made["stem_backing"])
    v, _ = sf.read(out / "stems" / "vocals.flac")
    assert np.abs(a + b - v).max() < 1e-3                    # together they are exactly the original vocals
    # they key-change like any vocal part
    p = render.render_pitch(out, {**{"stem_vocals": "stems/vocals.flac"}, **made}, 2)
    assert {"stem_lead_play", "stem_backing_play"} <= set(p)
    assert "stem_vocals_play" not in p          # the app plays lead + backing then: not shifted twice


def test_key_change_made_before_the_split_covers_lead_and_backing(tmp_path, monkeypatch):
    """Change key, then split lead/backing, then the same key again: lead and backing must come in
    that key too (not stuck in the original key next to everything else)."""
    from backend.webapp import run_render
    jid = "11111111-1111-4111-8111-111111111111"
    out = tmp_path / "jobs" / jid / "out"
    (out / "stems").mkdir(parents=True)
    lead = voice([220, 247, 262, 247])
    choir = 0.6 * voice([165, 185, 196, 185], formants=((500, 80), (1500, 90), (2500, 120)))
    sf.write(out / "stems" / "vocals.flac", np.stack([lead + choir] * 2, 1), SR)
    sf.write(out / "stems" / "bass.flac", np.stack([voice([110] * 4)] * 2, 1), SR)
    files = {"stem_vocals": "stems/vocals.flac", "stem_bass": "stems/bass.flac"}
    store = {jid: {"status": "done", "report": {"files": files}}}

    def fake_model(wav, folder):
        lw, bw = folder / "l.wav", folder / "b.wav"
        sf.write(lw, np.stack([lead] * 2, 1), SR)
        sf.write(bw, np.stack([choir] * 2, 1), SR)
        return lw, bw
    monkeypatch.setattr(render, "_karaoke", fake_model)
    first = run_render(tmp_path, store, "pitch", jid, {"semitones": 2, "key": f"{jid}:pitch:+2", "neighbours": False})
    assert "stem_lead_play" not in first["urls"]
    run_render(tmp_path, store, "voices", jid, {"key": f"{jid}:voices"})
    assert f"{jid}:pitch:+2" not in store                 # the old key change is forgotten...
    again = run_render(tmp_path, store, "pitch", jid, {"semitones": 2, "key": f"{jid}:pitch:+2", "neighbours": False})
    assert {"stem_lead_play", "stem_backing_play", "stem_bass_play"} <= set(again["urls"])   # ...and redone with them



def sung(f0, dur=5.0, formants=((700, 90), (1200, 110), (2600, 160), (3300, 200))):
    """A sung vowel from a voice model (glottal pulses through the throat's resonances in a row),
    with vibrato. Returns the sound and its filter, to know exactly how this singer sounds at any pitch."""
    t = np.arange(int(dur * SR)) / SR
    ph = np.cumsum(f0 * (1 + 0.01 * np.sin(2 * np.pi * 5.5 * t))) / SR
    src = np.zeros_like(t)
    src[np.where(np.diff(np.floor(ph)) > 0)[0]] = 1
    src = S.lfilter([1], [1, -0.98], src)
    y = src
    for fc, bw in formants:
        r, th = np.exp(-np.pi * bw / SR), 2 * np.pi * fc / SR
        y = S.lfilter([1 - r], [1, -2 * r * np.cos(th), r * r], y)

    def H(f):
        z, h = np.exp(1j * 2 * np.pi * f / SR), 1 / (1 - 0.98 * np.exp(-1j * 2 * np.pi * f / SR))
        for fc, bw in formants:
            r, th = np.exp(-np.pi * bw / SR), 2 * np.pi * fc / SR
            h = h * (1 - r) / (1 - 2 * r * np.cos(th) / z + r * r / z ** 2)
        return 20 * np.log10(np.abs(h))
    return (y / np.abs(y).max() * 0.5).astype(np.float32), H


def singer_error(y, f0, H):
    """How far the harmonics are from the same singer at pitch f0 (dB, level-independent)."""
    rows = []
    for a in range(SR, len(y) - 4096 - SR, 2048):
        spec = np.abs(np.fft.rfft(y[a:a + 4096] * np.hanning(4096)))
        f = np.fft.rfftfreq(4096, 1 / SR)
        rows.append([20 * np.log10(spec[(f > k * f0 * 0.95) & (f < k * f0 * 1.05)].max() + 1e-9)
                     for k in range(1, int(4000 / f0) + 1)])
    h = np.median(rows, 0)
    ideal = H(np.arange(1, len(h) + 1) * f0)
    return float(np.mean(np.abs((h - h.mean()) - (ideal - ideal.mean()))))


@pytest.mark.parametrize("f0,semis", [(350, -3), (350, -5), (250, -4), (450, -2)])
def test_key_down_keeps_the_singer(f0, semis):
    """Lower keys: the same singer singing lower, not a darker, different voice."""
    x, H = sung(f0)
    X = np.stack([x, x])
    target = f0 * 2 ** (semis / 12)
    plain = singer_error(render._rubberband(X, SR, semis, True).mean(0), target, H)
    singer_y = render._rubberband(X, SR, semis, "singer").mean(0)
    singer = singer_error(singer_y, target, H)
    assert singer < plain - 1.0 and singer < 5.0, (plain, singer)
    plain_y = render._rubberband(X, SR, semis, True).mean(0)
    assert abs(20 * np.log10(np.sqrt((singer_y ** 2).mean()) / np.sqrt((plain_y ** 2).mean()))) < 0.5


def test_old_key_changes_are_made_again(tmp_path):
    """Key changes made before a sound improvement are redone when next asked for."""
    from backend.webapp import _current
    assert not _current({"status": "done", "urls": {}})                         # made the old way
    assert _current({"status": "done", "urls": {}, "v": render.PITCH_VERSION})
    assert render.pitch_dir(tmp_path, 2).parts[-2:] == (f"v{render.PITCH_VERSION}", "+2")
