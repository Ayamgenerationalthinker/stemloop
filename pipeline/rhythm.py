"""Tempo, beat and downbeat analysis.

Uses the `beat_this` neural beat tracker when it is installed (cloud GPU image),
and falls back to a librosa-based tracker with our own downbeat finder.
"""
import numpy as np
import librosa

HOP = 512


_F2B = {}


def _beat_this(path):
    """Neural beats + downbeats. Returns (beats, downbeats) in seconds or None."""
    try:
        import torch
        from beat_this.inference import File2Beats
    except Exception:
        return None
    try:
        device = "cuda" if torch.cuda.is_available() else "cpu"
        if device not in _F2B:                       # load once per machine, reuse for every song
            _F2B[device] = File2Beats(checkpoint_path="final0", device=device, dbn=False)
        f2b = _F2B[device]
        beats, downbeats = f2b(str(path))
        beats, downbeats = np.asarray(beats, float), np.asarray(downbeats, float)
        if len(beats) < 8 or len(downbeats) < 2:
            return None
        return beats, downbeats
    except Exception:
        return None


def _band_onsets(y, sr):
    """Onset strength in low / mid / high bands (kick / snare / hats)."""
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=HOP))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)
    bands = [(20, 150), (150, 2500), (2500, 16000)]
    out = []
    for lo, hi in bands:
        sub = S[(freqs >= lo) & (freqs < hi)]
        env = librosa.onset.onset_strength(S=librosa.amplitude_to_db(sub, ref=np.max), sr=sr, hop_length=HOP)
        out.append(env / (env.max() + 1e-9))
    n = min(len(e) for e in out)
    return np.stack([e[:n] for e in out])


def _interp(env, times, sr):
    frames = times * sr / HOP
    idx = np.arange(env.shape[-1])
    if env.ndim == 1:
        return np.interp(frames, idx, env)
    return np.stack([np.interp(frames, idx, e) for e in env])


def _choose_downbeats(beats, drums, sr, harmonic=None, bass=None):
    """Pick meter (3 or 4) and which beat is '1' using harmony, bass and kick cues."""
    bands = _band_onsets(drums, sr)
    kick = _interp(bands[0], beats, sr)
    cues = [(0.15, kick)]
    harm = None
    if bass is not None and np.any(bass):
        b_env = librosa.onset.onset_strength(y=bass, sr=sr, hop_length=HOP)
        cues.append((0.3, _interp(b_env / (b_env.max() + 1e-9), beats, sr)))
    if harmonic is not None and np.any(harmonic):
        chroma = librosa.feature.chroma_cqt(y=harmonic, sr=sr, hop_length=HOP)
        chroma = librosa.util.sync(chroma, librosa.time_to_frames(beats, sr=sr, hop_length=HOP), aggregate=np.median)
        chroma = chroma[:, 1: len(beats) + 1]  # column k = segment starting at beat k
        change = np.r_[0, np.linalg.norm(np.diff(chroma, axis=1), axis=0)]
        change = change[: len(beats)]
        if len(change) < len(beats):
            change = np.pad(change, (0, len(beats) - len(change)))
        harm = change / (change.max() + 1e-9)
        cues.append((0.55, harm))

    feats = _interp(bands, beats, sr)  # (3, nbeats)
    bpm = 60.0 / float(np.median(np.diff(beats)))

    def evaluate(group):
        best_hc = [-1.0]
        reg = []
        for k in range(group, len(beats)):
            a, b = feats[:, k], feats[:, k - group]
            reg.append(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
        regularity = float(np.mean(reg)) if reg else 0.0
        best = None
        for phase in range(group):
            sel = np.arange(phase, len(beats), group)
            other = np.setdiff1d(np.arange(len(beats)), sel)
            accent = sum(w * (c[sel].mean() - c[other].mean()) for w, c in cues)
            score = accent + 0.5 * regularity
            hc = float(harm[sel].mean() - harm[other].mean()) if harm is not None else 0.0
            if best is None or score > best[0]:
                best = (score, phase, hc)
            best_hc[0] = max(best_hc[0], hc)
        return best[0], best[1], best[2], best_hc[0]

    # normal bar lengths, and (for fast-tracked tempos) bars twice as long: the beat
    # tracker often locks onto 8th notes in reggae / slow 12/8 songs.
    results = {g: evaluate(g) for g in (4, 3)}
    results[3] = (results[3][0] - 0.03,) + results[3][1:]  # mild preference for 4/4
    group = max(results, key=lambda g: results[g][0])
    # Chords usually change on the bar line. If they line up with every 8th (or 6th)
    # tracked beat much better than every 4th (or 3rd), the tracker is counting
    # 8th notes and the real bar is twice as long.
    # halve only when the result is still a normal tempo (>= 66 BPM): a 124 BPM praise
    # song must never become 62
    if bpm >= 132 and len(beats) >= 32 and harm is not None:
        base = results[group][3]  # best chord alignment any phase of the normal bar can get
        for g, small in ((8, 4), (6, 3)):
            r = evaluate(g)
            if group == small and r[2] > 0.05 and r[2] > 1.35 * max(base, 1e-6):
                results[g] = r
                group = g
                break
    if __import__("os").environ.get("SL_DEBUG"): print("groups", results)
    phase = results[group][1]
    downbeats = beats[phase::group]
    if group == 8:  # true tempo is half: keep every other beat, 4 beats per bar
        return 4, downbeats, beats[phase % 2::2]
    if group == 6:  # compound meter (6/8 or 12/8 feel): beats are the dotted quarters
        return 2, downbeats, beats[phase % 3::3]
    return group, downbeats, beats


def refine_grid(beats, y, sr):
    """Find the exact tempo and phase that best fit the drum hits.

    Returns grid beats if the song keeps a steady tempo (most studio songs), else None.
    """
    hop = 128
    env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    t = librosa.frames_to_time(np.arange(len(env)), sr=sr, hop_length=hop)
    lo, hi = beats[0] - 0.1, beats[-1] + 0.1
    m = (t >= lo) & (t <= hi)
    env, t = env[m], t[m]
    med = float(np.median(np.diff(beats)))
    best = None
    for P in med * np.linspace(0.96, 1.04, 801):
        z = np.sum(env * np.exp(-2j * np.pi * t / P))
        if best is None or abs(z) > best[0]:
            best = (abs(z), P, z)
    _, P, z = best
    offset = (-np.angle(z) / (2 * np.pi)) * P % P
    k0 = int(np.ceil((beats[0] - 0.05 - offset) / P))
    k1 = int(np.floor((beats[-1] + 0.05 - offset) / P))
    grid = offset + P * np.arange(k0, k1 + 1)
    # steadiness: does every 8-beat stretch sit on the same grid? (offset of each stretch in ms)
    w = 8 * P
    offs = []
    for a in np.arange(t[0], t[-1] - w / 2, w):
        mm = (t >= a) & (t < a + w)
        if env[mm].sum() > 0:
            zw = np.sum(env[mm] * np.exp(-2j * np.pi * t[mm] / P))
            offs.append(np.angle(zw * np.conj(z)) / (2 * np.pi) * P * 1000)
    offs = np.abs(np.array(offs)) if offs else np.array([1e9])
    # ignore the worst 10% (intros, endings, breakdowns)
    kept = np.sort(offs)[: max(1, int(np.ceil(len(offs) * 0.9)))]
    drift_ms = float(np.sqrt(np.mean(kept ** 2)))
    consistency = 1.0 if kept.max() < 25 else 0.0
    return (grid if consistency > 0.9 else None), P, drift_ms


def analyze(path, drums, sr, harmonic=None, bass=None):
    """Tempo, beats and bars.

    1. The tempo comes from the drums themselves (beatlock): the beat length at which the kicks
       and snares pile up. Trackers often get African gospel grooves wrong (90 BPM heard as 120).
    2. If the song keeps an exact tempo (played to a click), fit an exact grid to the drum hits:
       the most precise click there is.
    3. Otherwise (a live band) the beats follow the drummer's hits through the song, held to an
       even pulse. The neural tracker, when installed, only helps choose half or double time and
       where each bar starts.
    """
    from . import beatlock
    duration = len(drums) / sr
    env, dt = beatlock.drum_env(drums, sr)
    if env.sum() <= 0:
        raise ValueError("Could not find a steady beat in this song.")
    P = beatlock.best_period(env, dt)
    # where the drums play: the stretch an exact grid must fit
    sm = np.convolve(env, np.ones(int(2 / dt)) / int(2 / dt), mode="same")
    on = np.where(sm > 0.15 * sm.max())[0]
    seed = np.arange(on[0] * dt, on[-1] * dt, P) if len(on) else np.arange(0, duration, P)
    if len(seed) < 8:
        raise ValueError("Could not find a steady beat in this song.")
    grid, _, grid_drift = refine_grid(seed, drums, sr)
    if grid is not None:
        method = "grid"
        grid = beatlock.align(grid, env, dt)
        meter, downbeats, beats = _choose_downbeats(grid, drums, sr, harmonic, bass)
    else:
        method = "drums"
        res = _beat_this(path)
        hint = 60.0 / float(np.median(np.diff(res[0]))) if res is not None else None
        if hint:
            P = beatlock.best_period(env, dt, hint)
        beats = beatlock.settle(beatlock.track(env, dt, P, duration), env, dt)
        beats = beats[(beats >= 0) & (beats < duration)]
        if hint and abs(np.log2((60.0 / P) / hint)) < 0.04:
            # same tempo as the neural tracker: take its bar starts, kept regular
            nb, nd = res
            counts = [np.sum((nb >= x - 0.02) & (nb < y - 0.02)) for x, y in zip(nd[:-1], nd[1:])]
            meter = int(np.median(counts)) if counts else 4
            meter = meter if meter in (2, 3, 4, 6) else 4
            j = np.clip(np.searchsorted(beats, nd), 1, len(beats) - 1)
            j = np.where(np.abs(beats[j - 1] - nd) < np.abs(beats[j] - nd), j - 1, j)
            phase = int(np.argmax(np.bincount(j % meter, minlength=meter)))
            downbeats = beats[phase::meter]
        else:
            meter, downbeats, beats = _choose_downbeats(beats, drums, sr, harmonic, bass)

    ibi = np.diff(beats)
    med = float(np.median(ibi))
    bpm = 60.0 / med
    # straight-line fit: is the tempo steady (studio / click) or drifting (live band)?
    idx = np.round((beats - beats[0]) / med)
    A = np.vstack([idx, np.ones_like(idx)]).T
    (period, offset), *_ = np.linalg.lstsq(A, beats, rcond=None)
    resid = beats - (idx * period + offset)
    drift_ms = float(np.sqrt(np.mean(resid ** 2)) * 1000)
    if grid is not None:
        drift_ms = grid_drift
    steady = drift_ms < 25.0
    if steady:
        bpm = 60.0 / period

    return {
        "method": method,
        "bpm": float(bpm),
        "bpm_half": round(float(bpm) / 2, 2),
        "bpm_double": round(float(bpm) * 2, 2),
        "meter": int(meter),
        "steady_tempo": bool(steady),
        "tempo_drift_ms": round(drift_ms, 1),
        "beats": beats,
        "downbeats": np.asarray(downbeats, float),
    }
