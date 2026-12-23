"""Every key, 6 down to 6 up, through the same path the app uses (pieces shifted in parallel and
joined): the new note is right, the singer still sounds like the singer, and every part stays in time,
also across the joins between pieces."""
import subprocess

import numpy as np
import pytest
import scipy.signal as S

from backend import render
from tests.test_voices import SR, distance_db, voice

pytestmark = pytest.mark.skipif(subprocess.run(["which", "rubberband"], capture_output=True).returncode != 0,
                                reason="needs the rubberband tool")
KEYS = [-6, -5, -4, -3, -2, -1, 1, 2, 3, 4, 5, 6]
DUR = 45.0          # long enough for two joins between pieces


def held_note_hz(y, lo, hi):
    """The sung note's pitch (fundamental), measured over a long steady stretch."""
    seg = y[int(5 * SR):int(15 * SR)]
    f = np.fft.rfftfreq(len(seg), 1 / SR)
    s = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    band = (f > lo) & (f < hi)
    return float(np.sum(f[band] * s[band] ** 2) / np.sum(s[band] ** 2))   # centre of the fundamental


@pytest.mark.parametrize("n", KEYS)
def test_every_key_right_note_natural_voice(n):
    r = 2 ** (n / 12)
    v = voice([220] * 8, dur=DUR)
    y = render.shift_parts({"lead": (np.stack([v, v]), True)}, n, SR)["lead"].mean(0)
    # 1. the right note: within 10 cents (a tenth of a semitone)
    got = held_note_hz(y, 220 * r * 0.94, 220 * r * 1.06)
    cents = 1200 * np.log2(got / (220 * r))
    assert abs(cents) < 10, f"{n:+d}: {cents:+.1f} cents off"
    # 2. the same singer in the new key, not a chipmunk / DJ voice
    truth = voice([220 * r] * 8, dur=DUR)
    chipmunk = voice([220 * r] * 8, dur=DUR, formants=((700 * r, 80), (1220 * r, 90), (2600 * r, 120)))
    d, dc = distance_db(truth, y), distance_db(chipmunk, y)
    assert d < 3.5, f"{n:+d}: {d:.2f} dB from natural"
    if abs(n) >= 2:      # one semitone moves a chipmunk's formants only 6%: too close to tell apart
        assert d < dc - 0.5, f"{n:+d}: {d:.2f} dB from natural, {dc:.2f} dB from chipmunk"


@pytest.mark.parametrize("n", KEYS)
def test_every_key_stays_in_time_across_joins(n):
    x = np.zeros(int(DUR * SR), np.float32)
    t = np.arange(int(0.05 * SR)) / SR
    hits = np.arange(1, int(DUR) - 1, 1.5)
    for h in hits:
        i = int(h * SR)
        x[i:i + len(t)] += np.sin(2 * np.pi * 440 * t) * np.exp(-t * 60)
    y = render.shift_parts({"keys": (np.stack([x, x]), False)}, n, SR)["keys"].mean(0)
    env = np.abs(y)
    for h in hits:
        c = int(h * SR)
        w = env[c - int(0.2 * SR):c + int(0.2 * SR)]
        onset = (np.argmax(w > w.max() * 0.2) + c - int(0.2 * SR)) / SR
        assert abs(onset - h) < 0.005, f"{n:+d}: hit at {h}s landed at {onset:.4f}s"
    # no clicks where pieces join: the biggest sample-to-sample jump stays like the rest of the part
    jumps = np.abs(np.diff(y))
    assert jumps.max() < 1.5 * np.abs(np.diff(render._rubberband(np.stack([x, x]), SR, n, False).mean(0))).max() + 1e-3
