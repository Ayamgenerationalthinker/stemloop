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
    assert isinstance(r["chords"], list)


def test_chords_follow_a_progression():
    from pipeline.chords import detect_chords, SHARPS
    sr, bpm = 44100, 100
    beat = 60 / bpm
    def tone(f, d):
        t = np.arange(int(sr * d)) / sr
        return sum(np.sin(2 * np.pi * f * h * t) * (0.6 ** h) for h in (1, 2, 3))
    def chord(r, q, d):
        return sum(tone(220 * 2 ** ((r + s - 9) / 12), d) for s in ([0, 4, 7] if q == "" else [0, 3, 7]))
    seq = [(7, ""), (4, "m"), (0, ""), (2, "")] * 3          # G Em C D
    h = np.concatenate([chord(r, q, 4 * beat) for r, q in seq])
    out = detect_chords(h, sr, np.arange(0, len(h) / sr - 0.01, beat), key="G major")
    assert [c for _, _, c in out][:4] == ["G", "Em", "C", "D"]
    assert len(out) == len(seq)
    assert out[0][0] == 0 and abs(out[1][0] - 4 * beat) < 0.05


def test_flat_keys_spell_with_flats():
    from pipeline.chords import note_names
    assert note_names("Eb major")[10] == "Bb" and note_names("E major")[10] == "A#"
    assert note_names("G minor")[3] == "Eb"
