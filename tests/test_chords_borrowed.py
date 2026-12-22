"""Chords outside the key (bVII, II major) still come through, with a busy, noisy mix."""
import sys
sys.path.insert(0, ".")
import numpy as np
from pipeline.chords import detect_chords

SR = 22050
NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def chord_audio(root, minor, secs, rng):
    t = np.arange(int(secs * SR)) / SR
    r = NOTE[root]
    y = np.zeros_like(t)
    for iv in (0, 3 if minor else 4, 7, 12):
        f = 130.81 * 2 ** ((r + iv) / 12)
        y += sum(np.sin(2 * np.pi * f * k * t) / k ** 1.5 for k in (1, 2, 3))
    passing = 130.81 * 2 ** ((r + 2) / 12) * 2           # a passing note, quieter
    y += 0.25 * np.sin(2 * np.pi * passing * t) * (t % 0.6 < 0.15)
    return (y / 6 + 0.04 * rng.standard_normal(len(t))).astype(np.float32)


def test_borrowed_chords_and_noise():
    rng = np.random.default_rng(4)
    prog = [("G", 0), ("D", 0), ("E", 1), ("C", 0), ("F", 0), ("A", 0), ("D", 0), ("G", 0)] * 2
    beat = 0.6
    y = np.concatenate([chord_audio(r, m, 4 * beat, rng) for r, m in prog])
    beats = np.arange(0, len(y) / SR, beat)
    bass = np.concatenate([np.sin(2 * np.pi * 65.41 * 2 ** (NOTE[r] / 12) * np.arange(int(4 * beat * SR)) / SR).astype(np.float32)
                           for r, _ in prog])
    out = detect_chords(y, SR, beats, bass, "G major", len(y) / SR)
    want = [r + ("m" if m else "") for r, m in prog]
    got = []
    for i in range(len(prog)):                            # the chord in the middle of each bar
        t = (i * 4 + 2) * beat
        got.append(next(c for s, e, c in out if s <= t < e))
    right = sum(a == b for a, b in zip(want, got))
    assert right >= len(prog) - 1, list(zip(want, got))
