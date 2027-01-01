"""Pipeline tests on synthetic songs with known tempo and bars (no models needed)."""
import sys
sys.path.insert(0, ".")
import numpy as np
import pytest

from tests.synth import song
from pipeline.audio import save_wav, load_audio
from pipeline.process import process


def as_stems(stems):
    """Synthetic parts -> the stems the separator produces."""
    s = dict(stems)
    s["other"] = s.pop("piano")
    s["instrumental"] = s["drums"] + s["bass"] + s["other"]
    return s


@pytest.mark.parametrize("bpm,jitter,wander", [(76, 0, 0), (138, 12, 0), (96, 18, 0), (88, 8, 0.04)])
def test_tempo_and_outputs(tmp_path, bpm, jitter, wander):
    stems, info = song(bpm=bpm, jitter_ms=jitter, wander=wander)
    path = tmp_path / "mix.wav"
    save_wav(path, sum(stems.values()))
    rep = process(path, tmp_path / "out", stems=as_stems(stems))
    assert abs(rep["bpm"] - bpm) / bpm < 0.03 + wander
    assert rep["time_signature"] == "4/4"
    for k in ("stem_vocals_mp3", "stem_instrumental_mp3", "click_song_mp3"):
        assert k in rep["files"], k
    assert not any(k.startswith("loop") for k in rep["files"])
    # the click is as long as the song
    click = load_audio(tmp_path / "out" / rep["files"]["click_song"])
    assert abs(click.shape[1] / 44100 - rep["duration_seconds"]) < 0.1


