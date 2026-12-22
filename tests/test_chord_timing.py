"""Chords keep up with the song: one-beat changes, and changes pushed ahead of the beat."""
import sys
sys.path.insert(0, ".")
sys.path.insert(0, "tests")
import numpy as np
import pytest
from test_chords_borrowed import chord_audio, SR
from pipeline.chords import detect_chords

PROG = [("C", 0), ("G", 0), ("A", 1), ("F", 0), ("C", 0), ("E", 1), ("F", 0), ("G", 0)] * 3


@pytest.mark.parametrize("beats_per,push", [(4, 0.0), (2, 0.0), (1, 0.0), (4, 0.25)])
def test_chords_change_on_time(beats_per, push):
    rng = np.random.default_rng(7)
    beat = 0.5
    y = np.concatenate([chord_audio(r, m, beats_per * beat, rng) for r, m in PROG])
    if push:                                   # every change comes half a beat early, as in a gospel push
        y = np.concatenate([y[int(push * SR):], np.zeros(int(push * SR), np.float32)])
    dur = len(y) / SR
    out = detect_chords(y, SR, np.arange(0, dur, beat), None, "C major", dur)
    name = lambda i: PROG[min(i, len(PROG) - 1)][0] + ("m" if PROG[min(i, len(PROG) - 1)][1] else "")
    ts = np.arange(0.05, dur - 0.1, 0.05)
    right = np.mean([next((c for s, e, c in out if s <= t < e), "N") == name(int((t + push) // (beats_per * beat))) for t in ts])
    assert right > 0.95, right
    lags = []
    for k in range(1, len(PROG)):
        tc = k * beats_per * beat - push
        s = next((s for s, e, c in out if c == name(k) and s > tc - beats_per * beat / 2), None)
        lags.append(abs(s - tc))
    assert max(lags) < 0.1                      # shown within a tenth of a second of the real change
