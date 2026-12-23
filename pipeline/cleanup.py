"""Silence the gaps in separated parts.

A separated part is never perfectly clean: when the singer stops, the vocals part still carries a
faint trace of the band, and when the bass rests a trace of the keys stays behind. Soloing or
muting makes that trace audible. This gate turns a part right down while it is resting (its sound
falls far below its own normal level), and leaves it untouched while it plays, so the sound of
the part itself does not change.
"""
import numpy as np

HOP = 512
WIN = 2048


def _frame_power(x):
    """Mean power per hop-sized frame (window WIN), both channels together."""
    m = (x.astype(np.float32) ** 2).mean(0)
    pad = np.pad(m, (WIN // 2, WIN // 2 + HOP))
    c = np.concatenate([[0.0], np.cumsum(pad, dtype=np.float64)])
    n = 1 + len(m) // HOP
    starts = np.arange(n) * HOP
    return ((c[starts + WIN] - c[starts]) / WIN).astype(np.float32)


def _smooth(g, attack, release):
    """Gain follower: opens within `attack` frames, closes over `release` frames."""
    out = np.empty_like(g)
    a, r = 1.0 / max(attack, 1), 1.0 / max(release, 1)
    v = float(g[0])
    for i, x in enumerate(g):                      # ~15k frames for a 6-minute song: fast enough
        v += (x - v) * (a if x > v else r)
        out[i] = v
    return out


def gate(x, below_db=25.0, depth_db=30.0, attack_ms=10.0, release_ms=120.0, sr=44100):
    """Turn a part (channels, samples) down by `depth_db` wherever it is `below_db` under its
    normal playing level (the 90th percentile of its frame power)."""
    if x.size == 0:
        return x
    p = _frame_power(x)
    playing = p[p > p.max() * 1e-6] if p.max() > 0 else p
    if not len(playing):
        return x
    ref = np.percentile(playing, 90)
    open_ = (p >= ref * 10 ** (-below_db / 10)).astype(np.float32)
    # look ahead a little so a note's first moment is never cut
    look = max(1, int(0.02 * sr / HOP))
    open_ = np.maximum.reduce([np.roll(open_, -k) for k in range(look + 1)])
    floor = 10 ** (-depth_db / 20)
    g = floor + (1 - floor) * open_
    fr = sr / HOP / 1000.0
    g = _smooth(g, attack_ms * fr, release_ms * fr)
    gs = np.interp(np.arange(x.shape[1]), np.arange(len(g)) * HOP, g).astype(np.float32)
    return (x * gs).astype(np.float32)


GATED = ("vocals", "lead", "backing", "drums", "bass", "guitar", "piano", "other")


def silence_gaps(stems, sr=44100):
    """Gate every separated part (not the instrumental, which is the song minus the vocals)."""
    return {k: (gate(v, sr=sr) if k in GATED and hasattr(v, "shape") else v) for k, v in stems.items()}
