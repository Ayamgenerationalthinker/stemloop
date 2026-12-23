"""Parts go silent when they rest, and separator output keeps the song's level."""
import sys
import types

import numpy as np
import soundfile as sf

from pipeline import cleanup, separate

SR = 44100


def _tone(sec, f, amp):
    t = np.arange(int(sec * SR)) / SR
    return (amp * np.sin(2 * np.pi * f * t)).astype(np.float32)


def test_gate_silences_the_gaps_but_not_the_part():
    sing = _tone(2, 330, 0.3)
    trace = _tone(1, 120, 0.3 * 10 ** (-35 / 20))     # bleed 35 dB under the part, while it rests
    x = np.stack([np.concatenate([sing, trace, sing])] * 2)
    y = cleanup.gate(x)
    rest = slice(int(2.5 * SR), int(2.9 * SR))   # after the smooth fade-down
    db = lambda a: 10 * np.log10((a ** 2).mean() + 1e-20)
    assert db(y[:, rest]) < db(x[:, rest]) - 25          # the trace is gone
    play = slice(int(0.1 * SR), int(1.9 * SR))
    assert np.allclose(y[:, play], x[:, play], atol=1e-4)  # the part itself is untouched
    play2 = slice(int(3.05 * SR), int(4.9 * SR))           # it opens again in time for the next note
    assert np.allclose(y[:, play2], x[:, play2], atol=2e-3)


def test_gate_leaves_parts_that_never_rest():
    x = np.stack([_tone(3, 220, 0.2)] * 2)
    assert np.allclose(cleanup.gate(x), x, atol=1e-5)


def test_separator_output_keeps_the_song_level(tmp_path, monkeypatch):
    """audio-separator turns loud input down to a 0.9 peak and each output down again on its own;
    uvr_separate must hand back parts at the song's real level that add up to the song."""

    class FakeSeparator:
        def __init__(self, output_dir=None, normalization_threshold=0.9, **kw):
            self.output_dir, self.norm = output_dir, normalization_threshold
            self.model_instance = None

        def load_model(self, model_filename=None):
            pass

        def separate(self, path):
            y, sr = sf.read(path, dtype="float32", always_2d=True)
            norm = lambda a: a * (self.norm / np.abs(a).max()) if np.abs(a).max() > self.norm else a
            y = norm(y)
            lead = norm(y * 0.7)
            rest = norm(y - y * 0.7)
            outs = []
            for name, a in (("in_(Vocals)_m.wav", lead), ("in_(Instrumental)_m.wav", rest)):
                sf.write(f"{self.output_dir}/{name}", a, sr, subtype="FLOAT")
                outs.append(name)
            return outs

    mod = types.ModuleType("audio_separator.separator")
    mod.Separator = FakeSeparator
    monkeypatch.setitem(sys.modules, "audio_separator", types.ModuleType("audio_separator"))
    monkeypatch.setitem(sys.modules, "audio_separator.separator", mod)
    monkeypatch.setattr(separate, "_MODELS", {})
    song = np.stack([_tone(1, 200, 1.4), _tone(1, 300, 1.2)])   # louder than the separator allows
    out = separate.uvr_separate(song, SR, "fake.ckpt", "fake")
    voc = next(v for k, v in out.items() if "(vocals)" in k)
    inst = next(v for k, v in out.items() if "(instrumental)" in k)
    assert np.allclose(voc, song * 0.7, atol=1e-4)
    assert np.allclose(voc + inst, song, atol=1e-4)
