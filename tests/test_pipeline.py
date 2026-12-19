"""Pipeline tests on synthetic songs with known tempo and bars (no models needed)."""
import sys
sys.path.insert(0, ".")
import numpy as np
import pytest

from tests.synth import song
from pipeline.audio import save_wav, load_audio
from pipeline.loopclean import clean_loop, noise_report
from pipeline.process import process


def as_stems(stems):
    """Synthetic parts -> the stems the separator produces (loop = hats/shaker layer)."""
    s = dict(stems)
    s["other"] = s.pop("piano")
    s["instrumental"] = s["drums"] + s["bass"] + s["other"]
    s["loop"] = s["drums"] * 0.3
    return s


@pytest.mark.parametrize("bpm,jitter,wander", [(76, 0, 0), (138, 12, 0), (96, 18, 0), (88, 8, 0.04)])
def test_tempo_and_outputs(tmp_path, bpm, jitter, wander):
    stems, info = song(bpm=bpm, jitter_ms=jitter, wander=wander)
    path = tmp_path / "mix.wav"
    save_wav(path, sum(stems.values()))
    rep = process(path, tmp_path / "out", stems=as_stems(stems))
    assert abs(rep["bpm"] - bpm) / bpm < 0.03 + wander
    assert rep["time_signature"] == "4/4"
    for k in ("loop", "loop_mp3", "loop_click_mp3", "stem_vocals_mp3", "stem_instrumental_mp3", "click_song_mp3"):
        assert k in rep["files"], k
    # the full-song loop is as long as the song
    loop = load_audio(tmp_path / "out" / rep["files"]["loop"])
    assert abs(loop.shape[1] / 44100 - rep["duration_seconds"]) < 0.1


def test_cleaning_removes_bleed_and_haze():
    sr, n = 44100, 44100 * 8
    rng = np.random.default_rng(0)
    t = np.arange(n) / sr
    # loop: short noise bursts on 8th notes; bleed: a sung tone and keys under it
    hits = np.zeros(n)
    for k in range(int(8 / 0.25)):
        s0 = int(k * 0.25 * sr)
        L = int(0.04 * sr)
        hits[s0:s0 + L] += rng.standard_normal(L) * np.exp(-np.arange(L) / (0.008 * sr))
    voice = 0.3 * np.sin(2 * np.pi * 330 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.5 * t))
    keys = 0.2 * np.sin(2 * np.pi * 523 * t)
    leaked = hits + 0.08 * voice + 0.08 * keys
    loop = np.stack([leaked, leaked]).astype(np.float32)
    refs = [np.stack([voice, voice]).astype(np.float32), np.stack([keys, keys]).astype(np.float32)]
    before, after = noise_report(loop, sr), noise_report(clean_loop(loop, refs, sr), sr)
    assert after["between_hits_db"] < before["between_hits_db"] - 30
    assert after["between_hits_db"] < -60
