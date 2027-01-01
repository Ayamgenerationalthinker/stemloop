"""The metronome's beats: the right tempo, locked to the drummer.

Beat trackers get the tempo wrong on many African gospel grooves (a 90 BPM song with busy
kick patterns comes out as 120 or 135) and, even when right, they are loose one beat at a time
(the neural tracker works in 20 ms steps). A click that is off by 30 ms sounds sloppy, and a
click at the wrong tempo is useless. So the click is made here, from the drums part itself:

1. tempo: fold the drum hits over every tempo from 60 to 180 BPM, a few bars at a time; the beat
   length at which the kicks and snares pile up on the same spot is the song's beat;
2. beats: the path of beats that lands on the most drum hits while staying close to that beat
   length (held tight, so busy 16th-note patterns can't pull it off the beat);
3. each beat moves onto the drummer's actual hit, then is evened out with its neighbours: an
   even pulse, on the drummer's hits, that follows a live band when it speeds up or slows down.
"""
import numpy as np

SR = 22050
HOP = 128                # 5.8 ms analysis step
LAG = 2                  # steps
BINS = 96                # where-in-the-beat resolution when folding (about 7 ms at 90 BPM)


def drum_env(y, sr):
    """Attack strength of kick (most weight), snare and hats. Returns (env, seconds per step)."""
    import librosa
    y = np.asarray(y, np.float32)
    if y.ndim > 1:
        y = y.mean(0) if y.shape[0] < y.shape[1] else y.mean(1)
    if sr != SR:
        y = librosa.resample(y, orig_sr=sr, target_sr=SR)
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=HOP))
    f = librosa.fft_frequencies(sr=SR, n_fft=2048)
    env = 0
    for lo, hi, w in ((30, 150, 1.0), (150, 2500, 0.6), (5000, 11000, 0.15)):
        e = librosa.onset.onset_strength(S=librosa.amplitude_to_db(S[(f >= lo) & (f < hi)] + 1e-10, ref=np.max),
                                         sr=SR, hop_length=HOP)
        env = env + w * e / (np.percentile(e, 99) + 1e-9)
    env = np.maximum(env - np.median(env), 0)
    # the onset measure peaks ~2 steps after a hit starts: line it up with the attack itself
    env = np.concatenate([env[LAG:], np.zeros(LAG)])
    return np.asarray(env, np.float64), HOP / SR


def _fold(env, dt, P, a=0, z=None):
    """Fold env[a:z] at beat length P (s). Returns (how strongly hits pile up, beat time offset
    in seconds measured from time 0)."""
    z = len(env) if z is None else min(z, len(env))
    e = env[a:z]
    if len(e) < 4 or e.sum() <= 0:
        return 0.0, 0.0
    ph = ((np.arange(a, z) * dt) % P) / P
    k = np.minimum((ph * BINS).astype(int), BINS - 1)
    prof = np.bincount(k, weights=e, minlength=BINS) / np.maximum(np.bincount(k, minlength=BINS), 1)
    prof = np.convolve(np.concatenate([prof[-2:], prof, prof[:2]]), [0.25, 0.5, 1, 0.5, 0.25], "valid")
    j = int(np.argmax(prof))
    y0, y1, y2 = prof[j - 1], prof[j], prof[(j + 1) % BINS]
    den = y0 - 2 * y1 + y2
    off = 0.5 * (y0 - y2) / den if den < 0 else 0.0
    return float(prof[j] / (e.mean() + 1e-9)), ((j + 0.5 + off) / BINS) * P


def tempo_scores(env, dt, bpms=np.arange(60, 180.5, 0.5), span=16.0):
    """How well each tempo fits the drums, summed over short stretches (so drift doesn't blur it)."""
    n, w = len(env), int(span / dt)
    starts = list(range(0, max(1, n - w // 2), w // 2))
    scores = np.zeros(len(bpms))
    for s in starts:
        seg = env[s:s + w]
        if seg.sum() <= 0.02 * env.sum() / max(1, len(starts)):
            continue                                     # a stretch with no drums says nothing
        scores += np.array([_fold(env, dt, 60.0 / b, s, s + w)[0] for b in bpms]) * seg.sum()
    return bpms, scores / (scores.max() + 1e-12)


def best_period(env, dt, hint=None):
    """The beat length (s). A tracker's guess (hint, BPM) is kept when the drums agree with it
    (so its choice between half and double time stands); a guess the drums don't support is
    dropped. A tempo outside 70-140 BPM gives way to half or double time inside it when that fits
    about as well (a 62 BPM reading of a 124 BPM praise song)."""
    bpms, sc = tempo_scores(env, dt)

    def near(b):
        m = np.abs(bpms - b) <= max(1.5, 0.02 * b)
        return (bpms[m][int(np.argmax(sc[m]))], float(sc[m].max())) if m.any() else (b, 0.0)

    best = float(bpms[int(np.argmax(sc))])
    if hint and near(hint)[1] >= 0.8:
        best = near(hint)[0]
    elif not 70 <= best <= 140:
        # half or double time, when it fits about as well and is how people would count it
        for other in (best * 2, best / 2):
            b2, s2 = near(other)
            if s2 >= 0.8 and 70 <= b2 <= 140:
                best = b2
                break
    fine = np.arange(best - 1.0, best + 1.01, 0.05)
    _, fs = tempo_scores(env, dt, fine)
    return 60.0 / fine[int(np.argmax(fs))]


def track(env, dt, P, end=None):
    """Beats through the whole song at beat length P: the path of beats that lands on the most
    drum hits while keeping each beat close to P apart (dynamic programming, held tight so busy
    16th-note patterns can't pull it off the beat, loose enough to follow a live band)."""
    import librosa
    n = len(env) if end is None else max(len(env), int(end / dt) + 1)
    e = np.zeros(n)
    e[: len(env)] = env
    _, beats = librosa.beat.beat_track(onset_envelope=e, sr=SR, hop_length=HOP, bpm=60.0 / P,
                                       tightness=800, trim=False, units="time")
    beats = np.asarray(beats, float)
    # before the first and after the last beat the tracker found, carry on at the same tempo
    if len(beats) >= 2:
        head = beats[0] - P * np.arange(int(beats[0] / P), 0, -1)
        tail = beats[-1] + P * np.arange(1, int(max(0, n * dt - beats[-1]) / P) + 1)
        beats = np.r_[head[head >= 0], beats, tail]
    return beats


def settle(beats, env, dt, reach=0.03, window=2):
    """Each beat moves to the drummer's actual hit when there is a clear one within `reach` s;
    then each beat is averaged with the straight line through its neighbours (`window` beats
    either side), so the click follows the band closely but never jitters."""
    n = len(beats)
    if n < 5:
        return beats
    t = np.arange(len(env)) * dt
    hits, conf = beats.copy(), np.zeros(n)
    peaks = np.zeros(n)
    for i, b in enumerate(beats):
        a, z = np.searchsorted(t, b - reach), np.searchsorted(t, b + reach)
        if z - a < 3:
            continue
        seg = env[a:z] * np.exp(-0.5 * ((t[a:z] - b) / reach) ** 2)
        j = int(np.argmax(seg))
        if 0 < j < len(seg) - 1:
            y0, y1, y2 = seg[j - 1], seg[j], seg[j + 1]
            den = y0 - 2 * y1 + y2
            off = 0.5 * (y0 - y2) / den if den < 0 else 0.0
        else:
            off = 0.0
        hits[i] = t[a + j] + float(np.clip(off, -1, 1)) * dt
        peaks[i] = env[a + j]
    ref = np.percentile(peaks[peaks > 0], 70) if np.any(peaks > 0) else 1.0
    conf = np.clip(peaks / (ref + 1e-9), 0, 1) ** 2
    target = conf * hits + (1 - conf) * beats
    out = beats.copy()
    idx = np.arange(n, dtype=float)
    for i in range(n):
        lo, hi = max(0, i - window), min(n, i + window + 1)
        x, y = idx[lo:hi] - i, target[lo:hi]
        w = 0.2 + conf[lo:hi]
        A = np.vstack([np.ones_like(x), x]).T * np.sqrt(w)[:, None]
        coef, *_ = np.linalg.lstsq(A, y * np.sqrt(w), rcond=None)
        out[i] = coef[0]
    return np.maximum.accumulate(out)


def align(grid, env, dt):
    """Move an exact tempo grid so its beats sit on the drum hits (a grid fitted to the overall
    pulse can sit a few tens of ms early or late when a groove has strong pushes between beats)."""
    if len(grid) < 4:
        return grid
    P = float(np.median(np.diff(grid)))
    a, z = int(max(0, grid[0] - P) / dt), int((grid[-1] + P) / dt)
    _, off = _fold(env, dt, P, a, z)
    d = ((off - grid[0]) + P / 2) % P - P / 2
    return grid + d if abs(d) < P / 4 else grid


def lock(drums, sr, duration, hint_bpm=None):
    """drums: the drums part (or the mix when there are no drums). Returns (beats, bpm) covering
    the whole song, or (None, None) when there is nothing to lock to."""
    env, dt = drum_env(drums, sr)
    if env.sum() <= 0:
        return None, None
    P = best_period(env, dt, hint_bpm)
    beats = settle(track(env, dt, P, duration), env, dt)
    beats = beats[(beats >= 0) & (beats < duration)]
    if len(beats) < 4:
        return None, None
    return beats, 60.0 / float(np.median(np.diff(beats)))
