"""Synthetic test songs with known tempo, bars and grooves."""
import numpy as np

SR = 44100
rng = np.random.default_rng(0)


def kick():
    t = np.arange(int(0.35 * SR)) / SR
    f = 50 + 90 * np.exp(-t * 30)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9)


def snare():
    t = np.arange(int(0.25 * SR)) / SR
    return (0.6 * rng.standard_normal(len(t)) + 0.5 * np.sin(2 * np.pi * 190 * t)) * np.exp(-t * 18)


def hat(open_=False):
    t = np.arange(int((0.3 if open_ else 0.06) * SR)) / SR
    n = rng.standard_normal(len(t))
    n = np.diff(np.r_[0, np.diff(np.r_[0, n])])  # crude high-pass
    return 0.25 * n * np.exp(-t * (12 if open_ else 70))


SOUNDS = {"k": kick, "s": snare, "h": hat, "o": lambda: hat(True)}

# patterns: 16 steps per 4/4 bar -> list of (step, sound)
ONE_DROP = [(i, "h") for i in range(0, 16, 2)] + [(8, "k"), (8, "s")]
STEPPERS = [(i, "h") for i in range(0, 16, 2)] + [(0, "k"), (4, "k"), (8, "k"), (12, "k"), (8, "s")]
FILL = [(i, "s") for i in range(8, 16)] + [(0, "k"), (0, "o")]


def song(bpm=76.0, jitter_ms=0.0, intro_bars=2, seed=1, wander=0.0):
    """Returns (stems dict, info). Structure: intro (no drums) | verse one-drop x8 (fill on bar 8)
    | chorus steppers x8 (fill on bar 8) | verse x8."""
    r = np.random.default_rng(seed)
    bar = 4 * 60.0 / bpm
    plan = ["none"] * intro_bars
    for sec in ("verse", "chorus", "verse"):
        g = ONE_DROP if sec == "verse" else STEPPERS
        plan += [g] * 7 + [FILL]
    n_bars = len(plan)
    total = int((n_bars * bar + 2) * SR)
    drums, bass, keys = (np.zeros(total) for _ in range(3))
    roots = [55.0, 73.4, 82.4, 61.7]  # chord roots change every bar
    # bar start times; with wander the band speeds up and slows down (live feel)
    lens = bar * (1 + wander * np.sin(2 * np.pi * np.arange(n_bars) / 12))
    starts = 0.5 + np.r_[0, np.cumsum(lens)[:-1]]
    for b, pat in enumerate(plan):
        t_bar = starts[b]
        bar_b = lens[b]
        drift = 0.0
        if pat != "none":
            for step, s in pat:
                drift = r.normal(0, jitter_ms / 1000) if jitter_ms else 0.0
                st = int((t_bar + step * bar_b / 16 + drift) * SR)
                x = SOUNDS[s]()
                drums[st:st + len(x)] += x[: total - st]
        # bass note on the downbeat and beat 3, keys chord on the downbeat
        f = roots[b % 4]
        for beat in (0, 2):
            st = int((t_bar + beat * bar / 4) * SR)
            t = np.arange(int(bar / 2 * SR)) / SR
            note = 0.4 * np.sin(2 * np.pi * f * t) * np.exp(-t * 2)
            bass[st:st + len(note)] += note[: total - st]
        st = int(t_bar * SR)
        t = np.arange(int(bar * SR)) / SR
        chord = sum(np.sin(2 * np.pi * f * 4 * m * t) for m in (1, 1.26, 1.5)) * 0.08 * np.exp(-t * 1.5)
        keys[st:st + len(chord)] += chord[: total - st]
    st2 = lambda x: np.stack([x, x]).astype(np.float32)
    z = np.zeros((2, total), np.float32)
    stems = {"drums": st2(drums), "bass": st2(bass), "piano": st2(keys), "guitar": z, "other": z, "vocals": z}
    info = {"bpm": bpm, "bar": bar, "first_downbeat": 0.5, "intro_bars": intro_bars,
            "verse_bars": list(range(intro_bars, intro_bars + 8)) + list(range(intro_bars + 16, intro_bars + 24)),
            "chorus_bars": list(range(intro_bars + 8, intro_bars + 16)),
            "fill_bars": [intro_bars + 7, intro_bars + 15, intro_bars + 23], "starts": starts}
    return stems, info


def variant(f, i):
    """The same song as a different file (a few bytes added at the end), for tests that send many
    songs: the server treats an identical file from the same person as the same job."""
    name, data, kind = f
    return (name, data + b"\0" * (i + 1), kind)
