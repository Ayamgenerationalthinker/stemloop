"""Find the song's own drum grooves and cut them into seamless loops."""
import numpy as np
import librosa
from scipy.signal import resample_poly
from fractions import Fraction

from .rhythm import _band_onsets, HOP

STEPS = 48  # positions per bar (covers 16ths and triplets)


def _bar_features(drums_mono, sr, bars):
    """One vector per bar: kick/snare/hat onset pattern sampled on a fine grid."""
    from scipy.ndimage import gaussian_filter1d
    bands = _band_onsets(drums_mono, sr)
    # blur by ~25 ms so a slightly early/late hit still counts as the same pattern
    bands = gaussian_filter1d(bands, sigma=0.025 * sr / HOP, axis=1)
    idx = np.arange(bands.shape[1])
    feats, energy = [], []
    for a, b in zip(bars[:-1], bars[1:]):
        t = a + (b - a) * np.arange(STEPS) / STEPS
        fr = t * sr / HOP
        # each band normalised on its own so kick, snare and hats count equally
        parts = [np.interp(fr, idx, e) for e in bands]
        v = np.concatenate([p / (np.linalg.norm(p) + 1e-9) for p in parts])
        feats.append(v)
        s, e = int(a * sr), int(b * sr)
        energy.append(np.sqrt(np.mean(drums_mono[s:e] ** 2)) if e > s else 0.0)
    feats = np.array(feats)
    norms = np.linalg.norm(feats, axis=1, keepdims=True) + 1e-9
    return feats / norms, np.array(energy)


def _seg(feats, s, n):
    v = feats[s:s + n].reshape(-1)
    return v / (np.linalg.norm(v) + 1e-9)


def _groove_period(feats, active):
    """How many bars before the drum pattern repeats (1, 2 or 4)."""
    sims = {}
    for L in (1, 2, 4):
        vals = [feats[i] @ feats[i + L] for i in range(len(feats) - L) if active[i] and active[i + L]]
        sims[L] = float(np.median(vals)) if vals else 0.0
    best = max(sims.values())
    for L in (1, 2, 4):
        if sims[L] >= best - 0.04:
            return L, sims
    return 4, sims


def find_grooves(drums_mono, sr, downbeats, max_grooves=3):
    """Return the main groove and distinct alternate grooves (e.g. verse vs chorus)."""
    bars = np.asarray(downbeats)
    if len(bars) < 4:
        return [], {"reason": "song too short"}
    feats, energy = _bar_features(drums_mono, sr, bars)
    nb = len(feats)
    active = energy > 0.35 * np.median(energy[energy > 0]) if np.any(energy > 0) else np.zeros(nb, bool)
    period, sims = _groove_period(feats, active)
    n = max(period, 2)  # loops are at least 2 bars: more natural to play along with
    if nb < n + 1:
        n = period

    # fills / breaks: bars that don't match the bars one groove-period around them
    novelty = np.zeros(nb)
    for i in range(nb):
        nbrs = [feats[i] @ feats[j] for j in (i - period, i + period, i - 2 * period, i + 2 * period) if 0 <= j < nb]
        novelty[i] = 1 - max(nbrs) if nbrs else 0.0

    cands = []
    for s in range(0, nb - n + 1):
        if not active[s:s + n].all():
            continue
        v = _seg(feats, s, n)
        # how much this segment looks like the rest of the song (representative)
        others = [(_seg(feats, t, n) @ v) for t in range(0, nb - n + 1) if abs(t - s) >= n and active[t:t + n].all()]
        if not others:
            continue
        others = np.sort(others)[::-1]
        k = max(1, len(others) // 3)
        rep = float(np.mean(others[:k]))
        # is it repeated right before/after? (fills and breaks are not)
        # the loop must flow into itself the way the song flowed into the next segment
        has_next = s + 2 * n <= nb
        if has_next:
            rep_next = float(_seg(feats, s + n, n) @ v)
        elif s - n >= 0:
            rep_next = float(_seg(feats, s - n, n) @ v)
        else:
            rep_next = rep
        # internal consistency: each bar matches the bar one period later inside the loop
        inner = [feats[s + i] @ feats[s + i + period] for i in range(n - period)] if n > period else [1.0]
        score = 0.45 * rep + 0.35 * rep_next + 0.2 * float(np.mean(inner)) - 0.6 * float(novelty[s:s + n].max())
        if has_next:  # prefer loops that are followed by the same groove (clean seam)
            score += 0.03 - 0.1 * float(novelty[s + n])
        cands.append({"start_bar": s, "bars": n, "score": score, "vec": v,
                      "occurrences": int(np.sum(np.array(others) > 0.85)) + 1, "rep": rep})
    if not cands:
        return [], {"reason": "no steady drum groove found", "period": period}

    cands.sort(key=lambda c: c["score"], reverse=True)
    chosen = []
    for c in cands:
        if c["score"] < 0.55:
            break
        # a second loop must be a genuinely different groove, judged against how much
        # the main groove varies with itself (looser drummers vary more)
        limit = min(0.9, chosen[0]["rep"] - 0.05) if chosen else 1.0
        if all(c["vec"] @ g["vec"] < limit for g in chosen):
            # must not overlap an already chosen loop
            if all(abs(c["start_bar"] - g["start_bar"]) >= n for g in chosen):
                chosen.append(c)
        if len(chosen) >= max_grooves:
            break
    # alternate grooves need to be real sections, not a one-off
    main = chosen[:1] + [c for c in chosen[1:] if c["occurrences"] >= 2 and c["score"] >= 0.75]
    for c in main:
        c["start_time"] = float(bars[c["start_bar"]])
        c["end_time"] = float(bars[c["start_bar"] + n]) if c["start_bar"] + n < len(bars) else None
        c["confidence"] = round(float(np.clip((c["score"] - 0.55) / 0.4, 0, 1)), 2)
        del c["vec"], c["rep"]
    info = {"groove_period_bars": period, "bar_repeat_similarity": {str(k): round(v, 3) for k, v in sims.items()}}
    return main, info


def _snap_to_onset(y_mono, sr, t, window=0.03):
    """Move a bar line onto the actual drum hit so the loop starts on the transient."""
    env = librosa.onset.onset_strength(y=y_mono, sr=sr, hop_length=128)
    times = librosa.frames_to_time(np.arange(len(env)), sr=sr, hop_length=128)
    m = (times > t - window) & (times < t + window)
    if not m.any():
        return t
    seg = env[m]
    if seg.max() < 0.5 * np.percentile(env, 95):
        return t  # no clear hit on this beat (e.g. reggae one-drop): keep the grid
    return float(times[m][np.argmax(seg)]) - 0.004  # tiny pre-roll keeps the attack


def cut_loop(drums, sr, start, bars, beats_per_bar, bpm, steady, end_hint=None):
    """Cut a loop from stereo drum audio that repeats seamlessly at the exact tempo."""
    mono = drums.mean(axis=0)
    t0 = _snap_to_onset(mono, sr, start)
    if steady or end_hint is None:
        target = bars * beats_per_bar * 60.0 / bpm
    else:
        target = end_hint - start
    if end_hint is not None:
        t1 = _snap_to_onset(mono, sr, end_hint)
        actual = t1 - t0
    else:
        actual = target
    s0 = max(0, int(round(t0 * sr)))
    seg = drums[:, s0:s0 + int(round(actual * sr))]
    target_n = int(round(target * sr))
    # tiny timing correction (<3%) by resampling keeps the drum hits sharp
    if seg.shape[1] != target_n and seg.shape[1] > 0 and abs(seg.shape[1] / target_n - 1) < 0.03:
        frac = Fraction(target_n, seg.shape[1]).limit_denominator(2000)
        seg = resample_poly(seg, frac.numerator, frac.denominator, axis=1)
    seg = seg[:, :target_n]
    if seg.shape[1] < target_n:
        seg = np.pad(seg, ((0, 0), (0, target_n - seg.shape[1])))
    # short fades at the seam to remove clicks without softening the first hit
    fi, fo = int(0.001 * sr), int(0.006 * sr)
    seg = seg.copy()
    seg[:, :fi] *= np.linspace(0, 1, fi)
    seg[:, -fo:] *= np.cos(np.linspace(0, np.pi / 2, fo)) ** 2
    after = drums[:, s0 + int(round(actual * sr)):][:, : int(0.08 * sr)]
    return seg.astype(np.float32), seam_quality(seg, after, sr)


def seam_quality(loop, natural_next, sr):
    """Compare loop's start with what really followed it in the song (1.0 = identical feel)."""
    n = min(int(0.08 * sr), loop.shape[1], natural_next.shape[1])
    if n < 256:
        return None
    a = np.abs(librosa.stft(loop.mean(0)[:n], n_fft=512)).mean(1)
    b = np.abs(librosa.stft(natural_next.mean(0)[:n], n_fft=512)).mean(1)
    return round(float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9)), 3)
