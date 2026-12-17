"""Regression tests on synthetic songs with known answers. Run: pytest -q tests"""
import sys, numpy as np, pytest
sys.path.insert(0, ".")
from tests.synth import song
from pipeline.audio import save_wav
from pipeline.process import process


@pytest.mark.parametrize("bpm,jitter,wander", [(76, 0, 0), (138, 12, 0), (96, 18, 0), (88, 8, 0.04)])
def test_tempo_bars_and_loops(tmp_path, bpm, jitter, wander):
    stems, info = song(bpm=bpm, jitter_ms=jitter, wander=wander)
    path = tmp_path / "mix.wav"
    save_wav(path, sum(stems.values()))
    rep = process(path, tmp_path / "out", stems=stems)
    assert abs(rep["bpm"] - bpm) / bpm < 0.03 + wander
    assert rep["time_signature"] == "4/4"
    bars = np.arange(len(info["starts"]))
    found = set()
    for g in rep["grooves"]:
        b = np.interp(g["start_time"], info["starts"], bars)
        assert abs(b - round(b)) < 0.1, "loop must start on a bar line"
        covered = {round(b) + i for i in range(g["bars"])}
        assert not covered & set(info["fill_bars"]), "loop must not contain a fill"
        found.add("verse" if round(b) in info["verse_bars"] else "chorus")
    assert found == {"verse"}, "the main groove (the verse, heard most) should be found"
    # percussion loops: three styles, the recommended one first
    assert len(rep["percussion"]) == 3 and rep["percussion"][0]["recommended"]
    assert "perc_" + rep["percussion"][0]["style"] + "_full_mp3" in rep["files"]
