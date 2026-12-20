"""Guitar/piano split rules and key detection in the results."""
import sys
sys.path.insert(0, ".")
import numpy as np
import pipeline.separate as S


def test_split_other_keeps_real_parts_and_adds_up(monkeypatch):
    sr = 44100
    t = np.arange(sr * 4) / sr
    guitar = np.stack([np.sin(2 * np.pi * 196 * t)] * 2).astype(np.float32) * 0.3
    piano = np.stack([np.sin(2 * np.pi * 523 * t)] * 2).astype(np.float32) * 0.005  # barely there
    pad = np.stack([np.sin(2 * np.pi * 330 * t)] * 2).astype(np.float32) * 0.2
    other = guitar + piano + pad
    monkeypatch.setattr(S, "_run_demucs", lambda name, a, sr, d, sh: {"guitar": guitar, "piano": piano, "other": pad,
                                                                        "drums": 0 * pad, "bass": 0 * pad, "vocals": 0 * pad})
    out = S.split_other(other, sr, "cpu", 0)
    assert "guitar" in out and "piano" not in out  # piano too quiet: stays in "other"
    assert np.allclose(out["guitar"] + out["other"], other, atol=1e-5)


def test_split_other_failure_is_harmless(monkeypatch):
    def boom(*a):
        raise RuntimeError("no model")
    monkeypatch.setattr(S, "_run_demucs", boom)
    assert S.split_other(np.zeros((2, 1000), np.float32), 44100, "cpu", 0) == {}


def test_results_have_key_and_beats(tmp_path):
    import json
    from pipeline.process import process
    from tests.synth import song
    from tests.test_pipeline import as_stems
    from pipeline.audio import save_wav
    stems, _ = song(bpm=96)
    src = tmp_path / "mix.wav"
    save_wav(src, sum(stems.values()))
    process(src, tmp_path / "out", stems=as_stems(stems))
    r = json.loads((tmp_path / "out" / "report.json").read_text())
    assert r["key"] and r["key"].split()[1] in ("major", "minor")
    assert len(r["beats"]) > 20 and r["downbeats"] and r["meter"] in (2, 3, 4)
