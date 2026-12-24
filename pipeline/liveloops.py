"""Live loops: a song's sections as backing loops a musician can play in Ableton Live.

Everything comes from what processing already made: the separated parts (no separation is run
again) and the song's beats, bars and sections. A loop is the song's own drum and percussion part
for that section, exactly as played, with the rest of the band's leak taken out (a keyboard, guitar
or voice heard faintly in the drums), measured against the band's own separated parts.

A loop always starts and ends on a bar line, refined to the nearest drum hit, so its length is a
whole number of bars and its tempo is exact. The loop's last 10 ms are crossfaded into the sound
that comes just before its first downbeat in the song, so when a player jumps from the end back
to the start, it hears what the song itself would play: no click, no gap, no change to the groove.
Whether the music really repeats there is measured, not assumed: the bar the song plays after the
loop is compared with the loop's own first bar.

Light on purpose (numpy, soundfile, ffmpeg): it runs on the small key-change machines.
"""
import json
import os
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

import numpy as np

SR = 44100
SEAM = 0.010                 # seconds crossfaded at the loop point
SNAP = 0.030                 # bar lines move at most this far to land on the actual hit
RATES = (44100, 48000)
BITS = (16, 24)
MODES = ("loop",)


# ------------------------------------------------------------------ bars, tempo, time signature
def _beats_between(beats, a, b):
    beats = np.asarray(beats, float)
    return beats[(beats >= a - 0.03) & (beats < b - 0.03)]


def section_facts(report, start, end):
    """Bars, tempo and time signature of one stretch of the song, from the song's own beats and bars.
    Steadiness: a straight line through its bar lines (bar number against time); the band keeps
    time if no bar line strays more than 3% of a bar from it. Time signature only when bars agree."""
    downbeats = np.asarray(report.get("downbeats") or [], float)
    beats = np.asarray(report.get("beats") or [], float)
    bars = downbeats[(downbeats >= start - 0.05) & (downbeats < end - 0.05)]
    meter = int(report.get("meter") or 4)
    per_bar = [len(_beats_between(beats, a, b)) for a, b in zip(bars[:-1], bars[1:])]
    inside = _beats_between(beats, start, end + 0.05)
    ibi = np.diff(inside)
    facts = {"start": round(float(start), 3), "end": round(float(end), 3),
             "duration": round(float(end - start), 3), "bars": int(max(0, len(bars))),
             "bpm": None, "bpm_range": None, "steady": False, "time_signature": None}
    bpb = 2 if meter == 2 else meter
    edges = np.concatenate([bars, [end]]) if len(bars) and end - bars[-1] > 0.5 * np.median(np.diff(bars) if len(bars) > 1 else [end - bars[0]]) else bars
    if len(edges) >= 3:
        idx = np.arange(len(edges))
        slope, icpt = np.polyfit(idx, edges, 1)          # seconds per bar, on average
        worst = float(np.max(np.abs(edges - (idx * slope + icpt))) / slope)
        lens = np.diff(edges)
        facts["bpm_range"] = [round(float(60 * bpb / lens.max()), 1), round(float(60 * bpb / lens.min()), 1)]
        facts["steady"] = worst < 0.03
    elif len(ibi) >= 4:
        facts["bpm_range"] = [round(float(60 / np.percentile(ibi, 90)), 1), round(float(60 / np.percentile(ibi, 10)), 1)]
    if per_bar:
        agree = np.mean([c == meter for c in per_bar])
        if agree >= 0.8:                                 # only say it when the bars agree
            facts["time_signature"] = "6/8" if meter == 2 else f"{meter}/4"
    return facts


# ------------------------------------------------------------------ light features (numpy only)
def _mono22(x):
    m = x.mean(0) if x.ndim == 2 else x
    n = len(m) // 2 * 2
    return (m[:n:2] + m[1:n:2]) * 0.5                     # 22.05 kHz is plenty for these features


def _stft_mag(y, n=2048, hop=512):
    if len(y) < n:
        y = np.pad(y, (0, n - len(y)))
    frames = np.lib.stride_tricks.sliding_window_view(y, n)[::hop]
    return np.abs(np.fft.rfft(frames * np.hanning(n), axis=1)).T, hop  # (bins, frames)


def _flux(y, sr=22050, hop=512, n=1024):
    """Onset strength (spectral flux), one value per `hop` samples; value i belongs to time
    i * hop (each window is centred on its own time, so hits aren't placed early)."""
    y = np.pad(y, (n // 2, 0))
    S, hop = _stft_mag(y, n, hop)
    L = np.log1p(10 * S)
    f = np.maximum(0, np.diff(L, axis=1)).sum(0)
    return np.concatenate([[0.0], f]), hop / sr


def _chroma(y, sr=22050):
    S, hop = _stft_mag(y, 4096, 1024)
    freqs = np.fft.rfftfreq(4096, 1 / sr)
    keep = (freqs > 55) & (freqs < 5000)
    pc = np.round(12 * np.log2(freqs[keep] / 440.0)).astype(int) % 12
    C = np.zeros((12, S.shape[1]))
    np.add.at(C, pc, S[keep] ** 2)
    return C, hop / sr


def bar_features(backing, drums, bar_times):
    """Per bar: the backing's harmony (chroma) and the drums' rhythm pattern (onsets on a 48-step
    grid). Used to compare bars: does the song repeat here?"""
    b22, d22 = _mono22(backing), _mono22(drums)
    C, cstep = _chroma(b22)
    # the groove is in the kick, snare and percussion: compare their hits, below the hi-hats
    low = np.convolve(d22, np.ones(9) / 9, "same")          # ~2.4 kHz low-pass at 22.05 kHz
    F, fstep = _flux(low, hop=128)
    out = []
    for a, b in zip(bar_times[:-1], bar_times[1:]):
        ca, cb = int(a / cstep), max(int(a / cstep) + 1, int(b / cstep))
        h = C[:, ca:cb].mean(1)
        h = h / (np.linalg.norm(h) + 1e-9)
        steps = a + (b - a) * np.arange(48) / 48
        r = np.log1p(F[np.clip((steps / fstep).astype(int), 0, len(F) - 1)])
        r = np.convolve(r, [0.25, 0.5, 0.25], "same")
        r = r - r.mean()                         # the pattern, not the loudness: where the hits fall
        r = r / (np.linalg.norm(r) + 1e-9)
        out.append((h, r))
    return out


def _sim(f1, f2):
    """One number for ranking bars: rhythm counts more (in a vamp the chords repeat anyway)."""
    return 0.4 * float(np.dot(f1[0], f2[0])) + 0.6 * float(np.dot(f1[1], f2[1]))


def loop_score(feats, i, j):
    """How naturally bars i..j-1 loop: the song's bar j (what really comes next) against bar i
    (what the loop plays next), plus the bar before each. 1 = identical."""
    if j >= len(feats) or i >= len(feats):
        return None
    s = [_sim(feats[j], feats[i])]
    if j + 1 < len(feats) and i + 1 < j:
        s.append(_sim(feats[j + 1], feats[i + 1]))
    return round(float(np.mean(s)), 3)


def best_window(feats, first, last, n):
    """The n-bar stretch inside bars first..last-1 that loops most naturally (earliest on a tie)."""
    best = None
    for i in range(first, max(first, last - n) + 1):
        sc = loop_score(feats, i, i + n)
        if sc is not None and (best is None or sc > best[1] + 1e-3):
            best = (i, sc)
    return best


def seam_score(inst, drums, start, end, nbars):
    """Does the music repeat at the loop point? On the loop's own exact grid: the two bars the song
    plays after the loop's end against the loop's first two bars (what a loop plays next)."""
    bar = (end - start) / nbars
    if end + bar > inst.shape[1] / SR - 0.05:
        return None
    k = 2 if nbars >= 2 and end + 2 * bar <= inst.shape[1] / SR - 0.05 else 1
    times = [start + i * bar for i in range(k + 1)] + [end + i * bar for i in range(k + 1)]
    a0 = max(0, int((start - 1) * SR))
    seg = slice(a0, int((end + (k + 1) * bar) * SR) + 1)
    rel = [t - a0 / SR for t in times]
    f = bar_features(inst[:, seg], drums[:, seg], rel[:k + 1])
    g = bar_features(inst[:, seg], drums[:, seg], rel[k + 1:])
    h = float(np.mean([np.dot(x[0], y[0]) for x, y in zip(f, g)]))
    r = float(np.mean([np.dot(x[1], y[1]) for x, y in zip(f, g)]))
    return {"harmony": round(h, 3), "rhythm": round(r, 3)}


def repeat_label(score, consistency=None):
    """score: {harmony, rhythm} from seam_score. Measured on a steady gospel song: loops cut on the
    bar average rhythm 0.52 (0.29 to 0.77), half a bar off 0.09; harmony repeats in a vamp anyway."""
    if score is None:
        return "unknown", "The song ends here, so it can't be checked whether the music repeats."
    h, r = score["harmony"], score["rhythm"]
    # as alike at the join as the loop's own bars are to each other (a busy live groove is never
    # identical bar to bar, so its own steadiness is the yardstick)
    c = consistency if consistency is not None else 0.6
    if r >= 0.45 and r >= c - 0.15 and h >= 0.75:
        return "seamless", "The music repeats here: the loop plays on naturally."
    if r >= 0.25 and r >= c - 0.3 and h >= 0.6:
        return "close", "Close to repeating: the bar after this loop is a little different. Check it by ear."
    return "changes", ("The music changes after this point, so this doesn't repeat naturally. It is cut "
                       "on the bar lines and joins without a click, but the jump back will be heard.")


def drum_purity(drums, a, b):
    """Share of steady, pitched sound in the drum part over a loop: real drums are mostly hits;
    a high share means other instruments leaked into the drums (or tuned percussion)."""
    y = _mono22(drums[:, int(a * SR):int(b * SR)])
    if len(y) < 4096:
        return None
    S, _ = _stft_mag(y)
    S = S[(np.fft.rfftfreq(2048, 1 / 22050) > 100) & (np.fft.rfftfreq(2048, 1 / 22050) < 4000)] ** 2
    if S.shape[1] < 9:
        return None
    pad = np.pad(S, ((0, 0), (4, 4)), mode="edge")
    harm = np.median(np.lib.stride_tricks.sliding_window_view(pad, 9, axis=1), axis=2)  # steady in time
    padf = np.pad(S, ((4, 4), (0, 0)), mode="edge")
    perc = np.median(np.lib.stride_tricks.sliding_window_view(padf, 9, axis=0), axis=2)  # broad in pitch
    mh = harm ** 2 / (harm ** 2 + perc ** 2 + 1e-12)
    return round(float((mh * S).sum() / (S.sum() + 1e-12)), 3)


def purity_label(share):
    if share is None:
        return "unknown", ""
    if share < 0.35:
        return "clean", "Mostly drums and percussion."
    if share < 0.55:
        return "some", "Other instruments are faintly audible in the drums."
    return "leaky", ("Other instruments are clearly audible in the drums (or the percussion is tuned, "
                     "like talking drums or a percussion loop).")


def local_tempo(onset, step, a, b, near_bpm, bpb):
    """Tempo of the stretch a..b seconds (at least 30 s around it) straight from the drum hits:
    the strongest repeat in their pattern near the song's tempo (half and double allowed)."""
    mid, half = (a + b) / 2, max(15.0, (b - a) / 2)
    i0, i1 = int(max(0, mid - half) / step), int((mid + half) / step)
    seg = onset[i0:i1] - onset[i0:i1].mean()
    if len(seg) < int(8 / step):
        return None
    ac = np.correlate(seg, seg, "full")[len(seg) - 1:]
    best = None
    for target in (near_bpm, near_bpm * 2, near_bpm / 2):
        lo, hi = int(60 / (target * 1.08) / step), int(60 / (target / 1.08) / step) + 1
        if hi + 1 >= len(ac) or lo < 2:
            continue
        k = lo + int(np.argmax(ac[lo:hi]))
        if best is None or ac[k] > best[1]:
            best = (k, ac[k], target)
    if best is None:
        return None
    k = best[0]
    y0, y1, y2 = ac[k - 1], ac[k], ac[k + 1]
    d = 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2) if (y0 - 2 * y1 + y2) != 0 else 0.0
    bpm = 60 / ((k + d) * step)
    while bpm > near_bpm * 1.4:                  # report it in the song's own beat
        bpm /= 2
    while bpm < near_bpm / 1.4:
        bpm *= 2
    return float(bpm)


def fit_start(onset, step, t0, beat, n_beats, reach=0.15):
    """Slide the grid (n_beats of length `beat` from about t0) to where the drum hits line up best,
    within `reach` seconds: one bar line can be tens of ms off, the hits of a whole loop are not."""
    best, best_t = -1.0, t0
    for off in np.arange(-reach, reach + 1e-9, step / 2):
        t = t0 + off
        if t < 0:
            continue
        pos = (t + np.arange(n_beats) * beat) / step
        i = np.clip(np.round(pos).astype(int), 0, len(onset) - 1)
        sc = float(np.maximum(onset[i], np.maximum(onset[np.clip(i - 1, 0, len(onset) - 1)],
                                                   onset[np.clip(i + 1, 0, len(onset) - 1)]) * 0.5).sum())
        # a little preference for staying near the tracker's bar line (it knows which beat is "1")
        sc *= 1 - 0.3 * abs(off) / reach
        if sc > best:
            best, best_t = sc, t
    return best_t


def refine_tempo(pmono, start, beat, n_beats):
    """The beat length from the hits themselves: where each beat's hit begins (to the sample, see
    attack), then a straight line through those times; a player's few ms either way averages out.
    Hits more than 15 ms off the line (a flam, a missed beat) are left out of the fit."""
    k, t = [], []
    for i in range(1, n_beats + 1):
        e = start + i * beat
        h = attack(pmono, e, reach=0.03)
        if h != e:
            k.append(i)
            t.append(h)
    if len(k) < max(4, n_beats // 3):
        return beat
    k, t = np.array(k, float), np.array(t)
    for _ in range(2):
        slope, icpt = np.polyfit(k, t, 1)
        ok = np.abs(t - (k * slope + icpt)) < 0.015
        if ok.sum() < 4:
            break
        k, t = k[ok], t[ok]
    slope, icpt = np.polyfit(np.concatenate([[0.0], k]), np.concatenate([[start], t]), 1)
    return float(slope) if abs(slope / beat - 1) < 0.01 else beat


def tempo_spread(onset, step, a, b, near_bpm, bpb):
    """Tempo in 8 s windows across a..b: [lowest, highest] BPM, or None for a short loop."""
    if b - a < 12:
        return None
    vals = [local_tempo(onset, step, t, t + 8, near_bpm, bpb) for t in np.arange(a, b - 8 + 1e-9, 4)]
    vals = [v for v in vals if v]
    return [round(min(vals), 1), round(max(vals), 1)] if len(vals) >= 2 else None


def grid_fit(onset, step, start, beat, n_beats):
    """How far the drum hits sit from a straight grid of n_beats from start (median, seconds)."""
    devs = []
    for i in range(n_beats + 1):
        t = start + i * beat
        a, b = int((t - 0.06) / step), int((t + 0.06) / step) + 1
        seg = onset[max(0, a):b]
        if len(seg) and seg.max() > 2 * np.median(onset):
            devs.append(abs((max(0, a) + int(np.argmax(seg))) * step - t))
    return float(np.median(devs)) if len(devs) >= max(4, n_beats // 3) else None


# ------------------------------------------------------------------ the loop alone
def _stft(y, n=2048, hop=512):
    w = np.hanning(n + 1)[:-1].astype(np.float32)
    pad = np.pad(y, (n // 2, n // 2 + n))
    frames = np.lib.stride_tricks.sliding_window_view(pad, n)[::hop]
    return np.fft.rfft(frames * w, axis=1).T, w           # (bins, frames)


def _istft(X, w, length, n=2048, hop=512):
    frames = np.fft.irfft(X.T, n=n, axis=1) * w
    out = np.zeros(hop * (frames.shape[0] - 1) + n)
    norm = np.zeros_like(out)
    for i, f in enumerate(frames):
        out[i * hop:i * hop + n] += f
        norm[i * hop:i * hop + n] += w ** 2
    out /= np.maximum(norm, 1e-8)
    return out[n // 2:n // 2 + length]


class Pulse:
    """The drum part's hits, for comparing stretches of the beat quickly (where the hits fall)."""
    def __init__(self, drums):
        self.flux, self.step = _flux(_mono22(drums), hop=128)

    def pattern(self, t, length, steps):
        g = t + length * np.arange(steps) / steps
        r = np.log1p(self.flux[np.clip((g / self.step).astype(int), 0, len(self.flux) - 1)])
        r = np.convolve(r, [0.25, 0.5, 0.25], "same")
        r = r - r.mean()
        return r / (np.linalg.norm(r) + 1e-9)


def no_leak(y, rest, n_fft=4096, strength=0.5):
    """Take out the band leaking into the drum part. `rest` is everything else the song plays at
    the same moments (keys, guitar, bass, voices), from their own separated parts. A leak is a faint
    copy of them at the same time and pitch: where the drum part is only a shadow of `rest`, it is
    removed (gain D^2 / (D^2 + (s*R)^2): a copy 20 dB down loses ~26 dB more); where the drums are
    really playing, even under a loud keyboard, they stay. A conga or talking drum is kept unless
    the band is far louder on that very pitch at that very moment."""
    hop = n_fft // 4
    out = np.zeros_like(y)
    for ch in range(y.shape[0]):
        X, w = _stft(y[ch].astype(np.float64), n_fft, hop)
        R, _ = _stft(rest[min(ch, rest.shape[0] - 1)].astype(np.float64), n_fft, hop)
        D2, R2 = np.abs(X) ** 2, (strength * np.abs(R)) ** 2
        mask = D2 / (D2 + R2 + 1e-12)
        out[ch] = _istft(X * mask, w, y.shape[1], n_fft, hop)
    return out


HOP_R = 128                  # STFT hop for the repeating-percussion model (2.9 ms)
N_R = 2048


def _hp_ramp(n=N_R, sr=SR, lo=90.0, hi=170.0):
    """Gain per STFT bin: nothing below `lo`, everything above `hi`. Kick drums and floor toms
    live down there; bells, shakers, cowbells and claps don't."""
    f = np.fft.rfftfreq(n, 1 / sr)
    return np.clip((f - lo) / (hi - lo), 0, 1)[:, None]


def pitched_part(y, n=2048, hop=256, above=300.0):
    """The ringing, pitched part of a sound: a cowbell, agogo, bell or wood block rings at a few
    fixed pitches; a snare, clap or rim is a burst of noise spread over every pitch. Each moment
    keeps the pitches that stand well above their neighbours, and nothing below `above` (a snare's
    body, a tom). Used on the drum model's snare part, where the bells of a loop end up."""
    f = np.fft.rfftfreq(n, 1 / SR)
    out = np.zeros_like(y)
    from scipy.ndimage import median_filter, uniform_filter1d
    for ch in range(y.shape[0]):
        X, w = _stft(y[ch].astype(np.float64), n, hop)
        A = np.abs(X)
        base = median_filter(A, size=(15, 1), mode="nearest") + 1e-9
        peak = np.clip((A / base - 2.0) / 3.0, 0, 1)
        peak = uniform_filter1d(peak, 3, axis=1)            # a ring lasts; a noise spike doesn't
        peak[f < above] = 0
        out[ch] = _istft(X * peak, w, y.shape[1], n, hop)
    return out.astype(np.float32)


def percussion_from_kit(parts):
    """The loop's sounds out of the drum model's parts {kick, snare, toms, hh, ride, crash}: the
    shakers and hi-hat-like ticks (the model's hh part) and the bells (the pitched part of its snare
    part). The kick, the snare itself, the toms and the cymbals are left out."""
    hh = parts.get("hh")
    sn = parts.get("snare")
    out = None
    for x in (hh, pitched_part(sn) if sn is not None else None):
        if x is not None:
            out = x.copy() if out is None else out + x[:, :out.shape[1]]
    return out


def even_bars(times):
    """Bar lines for a programmed loop: evenly spaced (a straight line through the measured ones,
    which wobble a few ms with the drummer and the beat tracker)."""
    t = np.asarray(times, float)
    if len(t) < 3:
        return list(t)
    k = np.arange(len(t))
    slope, icpt = np.polyfit(k, t, 1)
    fit = icpt + slope * k
    if np.max(np.abs(fit - t)) > 0.06:                   # the band moves: keep the real bar lines
        return list(t)
    return list(fit)


def _cycle_alike(y, a, P, count=8):
    """How alike consecutive stretches of length P are, from a (log spectrogram correlation)."""
    hop = 512
    v = []
    for k in range(count):
        i0, i1 = int((a + k * P) * SR), int((a + (k + 1) * P) * SR)
        L = int(P * SR)
        if i1 + L > y.shape[0]:
            break
        A = np.log1p(np.abs(_stft(y[i0:i0 + L].astype(np.float64), 1024, hop)[0]) * 100)
        B = np.log1p(np.abs(_stft(y[i1:i1 + L].astype(np.float64), 1024, hop)[0]) * 100)
        v.append(np.corrcoef(A.ravel(), B.ravel())[0, 1])
    return float(np.median(v)) if v else 0.0


def loop_period(perc, a, b, bar_guess, bpb=4):
    """The exact length of one bar of the loop between a and b (seconds), measured from the loop's
    own hits, not from the beat tracker (which a bell pattern like 3+3+2 easily fools: Judikay's
    loop is 90 BPM, a tracker hears 120). Candidates are the lags where the percussion lines up with
    itself (1 to 6.5 s); the one where whole stretches sound most alike wins; when two are about as
    good, the one giving a usual tempo (65-150 BPM in bpb beats) and then the shorter. Refined to a
    fraction of a millisecond. None if nothing repeats."""
    seg = perc[:, int(max(0, a) * SR):int(b * SR)]
    on, step = _flux(_mono22(seg), hop=128)
    e = np.log1p(on * 100)
    e = e - e.mean()
    if len(e) * step < 4.0:
        return None
    def ac(lag):
        i = int(lag)
        f = lag - i
        x = e[: len(e) - i - 1]
        y = (1 - f) * e[i:len(e) - 1] + f * e[i + 1:]
        return float(np.dot(x, y) / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-9))
    hi = min(6.5, len(e) * step / 2.2)
    lags = np.arange(int(1.0 / step), int(hi / step))
    if len(lags) < 3:
        return None
    v = np.array([ac(l) for l in lags])
    from scipy.signal import find_peaks
    pk, _ = find_peaks(v, distance=max(1, int(0.15 / step)))
    pk = pk[np.argsort(-v[pk])][:6]
    if not len(pk):
        return None
    mono = seg.mean(0)
    cands = []
    for k in pk:
        fine = np.arange(lags[k] - 1, lags[k] + 1, 0.05)
        P = float(fine[int(np.argmax([ac(l) for l in fine]))] * step)
        cands.append((P, _cycle_alike(mono, 0.0, P)))
    top = max(c[1] for c in cands)
    if top < 0.3:
        return None
    near = [c for c in cands if c[1] >= top - 0.06]
    # the beat tracker's bar (or half or twice it), when one of the good ones agrees with it
    agree = [c for c in near if any(abs(c[0] / (bar_guess * m) - 1) < 0.03 for m in (0.5, 1, 2))]
    if agree:
        P = min(agree, key=lambda c: abs(np.log(c[0] / bar_guess)))[0]
    else:
        usual = [c for c in near if 65 <= 60 * bpb / c[0] <= 150] or near
        P = min(usual, key=lambda c: c[0])[0]
    # finer: the same hits many bars later (an error of 1 ms a bar would be 8 ms over 8 bars)
    total = len(e) * step
    for m in range(int(total / P) - 1, 1, -1):
        L0 = m * P / step
        if L0 + 3 >= len(e) * 0.9:
            continue
        fine = np.arange(L0 - 3, L0 + 3, 0.05)
        v = [ac(l) for l in fine]
        if max(v) > 0.25:
            return float(fine[int(np.argmax(v))] * step / m)
    return P


def bar_one(drums, a, b, P):
    """Where beat 1 falls in a loop of bar P between a and b: the place in the bar where the kick
    (the drum part below 150 Hz) lands hardest, bar after bar. Returns the first such time >= a."""
    seg = drums[:, int(max(0, a) * SR):int(b * SR)].mean(0)
    hop = 128
    X, _ = _stft(seg.astype(np.float64), 2048, hop)
    f = np.fft.rfftfreq(2048, 1 / SR)
    low = np.log1p(np.abs(X[f < 150]).sum(0) * 10)
    on = np.maximum(0, np.diff(low, prepend=low[0]))
    F = P * SR / hop
    nb = int(len(on) / F)
    if nb < 2:
        return a
    fold = np.zeros(int(F) + 1)
    for k in range(nb):
        i = int(round(k * F))
        m = min(len(fold), len(on) - i)
        fold[:m] += on[i:i + m]
    fold = np.convolve(fold, np.ones(5) / 5, "same")
    t = max(0.0, a) + int(np.argmax(fold[:int(F)])) * hop / SR
    if t - a > P - 0.06:                     # just before a: the bar starts right at a
        t = max(0.0, t - P)
    return t


def repeating_percussion(perc, cycle_starts, cycle_len):
    """The part of the percussion that comes back the same every cycle (one or two bars) across a
    whole section: the programmed loop (a bell, cowbell, shaker, clap pattern) that runs from the
    start of the section to the end. A drummer's own hits change from bar to bar (fills, accents,
    a snare that moves), so they fall away; anything below the bells (kick, low toms) is cut too.
    REPET (Rafii and Pardo): the median of the section's cycles is the repeating spectrum, and each
    moment keeps at most that much of its own sound.
    perc: (channels, samples), cycle_starts: seconds, cycle_len: seconds.
    Returns (audio of the same shape, share): share[k] is how much of cycle k is the repeating loop
    (energy kept / energy before), 0..1."""
    hop, n = HOP_R, N_R
    F = max(4, int(round(cycle_len * SR / hop)))
    s_frames = [int(round(t * SR / hop)) for t in cycle_starts]
    out = np.zeros_like(perc)
    ramp = _hp_ramp()
    keep = np.zeros(len(s_frames))
    total = np.zeros(len(s_frames))
    for ch in range(perc.shape[0]):
        X, w = _stft(perc[ch].astype(np.float64), n, hop)
        A = np.abs(X)
        nf = A.shape[1]
        good = [s for s in s_frames if s >= 0 and s + F <= nf]
        if len(good) < 3:                       # too short to tell what repeats: keep it all
            out[ch] = _istft(X * ramp, w, perc.shape[1], n, hop)
            keep += 1
            total += 1
            continue
        model = np.median(np.stack([A[:, s:s + F] for s in good]), axis=0)
        # every frame's place in its cycle (frames before the first cycle count back from its end)
        idx = np.full(nf, -1)
        for s in s_frames:
            a, b = max(0, s), min(nf, s + F)
            if a < b:
                idx[a:b] = np.arange(a - s, b - s)
        first = s_frames[0]
        pre = np.arange(0, max(0, min(first, nf)))
        idx[pre] = (F - ((first - pre) % F)) % F
        last = max(s_frames) + F
        post = np.arange(min(nf, max(0, last)), nf)
        idx[post] = (post - last) % F
        M = model[:, idx]
        mask = np.minimum(M, A) / (A + 1e-12) * ramp
        Y = X * mask
        out[ch] = _istft(Y, w, perc.shape[1], n, hop)
        for k, s in enumerate(s_frames):
            a, b = max(0, s), min(nf, s + F)
            if a < b:
                keep[k] += float((np.abs(Y[:, a:b]) ** 2).sum())
                total[k] += float((np.abs(X[:, a:b] * ramp) ** 2).sum())
    share = np.where(total > 0, keep / np.maximum(total, 1e-12), 0.0)
    return out.astype(np.float32), share


def choose_cycle(perc, bar_times):
    """1 or 2 bars: how long the percussion takes to come round, from how alike each cycle is to
    the next."""
    def alike(step):
        hop = 512
        y = perc.mean(0)
        v = []
        for i in range(0, len(bar_times) - 2 * step, step):
            a, b, c = (int(bar_times[i + j * step] * SR) for j in range(3))
            L = min(b - a, c - b)
            if L < hop * 4:
                continue
            A = np.log1p(np.abs(_stft(y[a:a + L].astype(np.float64), 1024, hop)[0]) * 100)
            B = np.log1p(np.abs(_stft(y[b:b + L].astype(np.float64), 1024, hop)[0]) * 100)
            v.append(np.corrcoef(A.ravel(), B.ravel())[0, 1])
        return float(np.median(v)) if v else 0.0
    one, two = alike(1), alike(2)
    return (2 if two > one + 0.05 else 1), max(one, two)


def attack(pulse, t, reach=0.02):
    """The exact sample where the hit near t begins: the last moment before its peak where the
    sound is still below a tenth of that peak (0.5 ms envelope). Cutting here keeps the whole hit."""
    a, b = max(0, int((t - reach) * SR)), min(pulse.shape[-1], int((t + reach) * SR))
    if b - a < 64:
        return t
    m = np.abs(pulse[a:b])
    env = np.convolve(m, np.ones(22) / 22, "same")
    k = int(np.argmax(env))
    if env[k] <= 4 * (np.median(env) + 1e-9):
        return t                                  # no clear hit here: keep the bar line
    below = np.where(env[:k] < 0.1 * env[k])[0]
    return (a + (below[-1] + 1 if len(below) else 0)) / SR


def snap(t, onset, step, window=SNAP):
    """Move a bar line to the strongest hit within `window` seconds, so a loop starts on the beat."""
    if onset is None:
        return t
    a, b = int(max(0, t - window) / step), int((t + window) / step) + 1
    seg = onset[a:b]
    if not len(seg) or seg.max() <= 0:
        return t
    k = int(np.argmax(seg))
    return (a + k) * step if seg[k] > 1.5 * np.median(onset[max(0, a - 40):b + 40]) else t


def cut_loop(x, start, end, sr=SR, seam=SEAM):
    """Samples start..end, with the last `seam` seconds blended into what the song plays just
    before `start`: jumping from the end back to the start then continues the song's own sound."""
    a, b = int(round(start * sr)), int(round(end * sr))
    y = x[:, a:b].astype(np.float32).copy()
    f = int(seam * sr)
    if a >= f and y.shape[1] > 4 * f:
        w = np.sin(np.linspace(0, np.pi / 2, f, dtype=np.float32)) ** 2
        y[:, -f:] = y[:, -f:] * (1 - w) + x[:, a - f:a] * w
    elif y.shape[1] > 4 * f:                     # loop at the very start of the song: fade the edge
        y[:, :f] *= np.linspace(0, 1, f, dtype=np.float32)
        y[:, -f:] *= np.linspace(1, 0, f, dtype=np.float32)
    return y


def write_wav(path, y, rate=44100, bits=24, sr=SR):
    """WAV at 44.1 or 48 kHz, 16 or 24-bit (16-bit dithered). 48 kHz uses ffmpeg's resampler."""
    import soundfile as sf
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    peak = float(np.abs(y).max()) if y.size else 0.0
    if peak > 0.999:                             # never clip: a quiet copy beats a broken one
        y = y * (0.999 / peak)
    if rate == sr and bits == 24:
        sf.write(str(path), y.T, sr, subtype="PCM_24")
        return path
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "in.wav"
        sf.write(str(src), y.T, sr, subtype="FLOAT")
        af = f"aresample={rate}:resampler=soxr:precision=28" if rate != sr else "anull"
        if bits == 16:
            af += ",aresample=dither_method=triangular"
        codec = "pcm_s24le" if bits == 24 else "pcm_s16le"
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-af", af, "-ar", str(rate), "-c:a", codec, str(path)]
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode != 0:                    # no soxr in this ffmpeg: its own resampler
            cmd[cmd.index("-af") + 1] = af.replace(":resampler=soxr:precision=28", "")
            subprocess.run(cmd, check=True, capture_output=True)
    return path


# ------------------------------------------------------------------ the whole request
def _clean(name, default="Section"):
    name = re.sub(r"[^\w\- ]+", "", str(name or ""), flags=re.UNICODE).strip()
    return re.sub(r"\s+", " ", name)[:40] or default


def _load(out_dir, files, key):
    import soundfile as sf
    p = files.get(f"stem_{key}")
    if not p or not (Path(out_dir) / p).is_file():
        return None
    x, sr = sf.read(str(Path(out_dir) / p), dtype="float32", always_2d=True)
    return x.T


def plan_sections(report, sections):
    """Each requested section as bar numbers on the song's bar grid. `sections`: dicts with
    name, start, end (seconds), and length: "whole" or a number of bars (2, 4, 8, 16)."""
    downbeats = [float(b) for b in report.get("downbeats") or []]
    duration = float(report.get("duration_seconds") or (downbeats[-1] if downbeats else 0))
    if len(downbeats) < 4:
        raise ValueError("This song has no clear bars, so it can't be cut into loops.")
    grid = downbeats + [duration]
    out = []
    for k, s in enumerate(sections):
        a = int(np.argmin([abs(t - float(s["start"])) for t in grid]))
        b = int(np.argmin([abs(t - float(s["end"])) for t in grid]))
        if b <= a:
            b = min(a + 1, len(grid) - 1)
        if b <= a:
            raise ValueError(f"\"{s.get('name')}\" is shorter than one bar.")
        length = s.get("length", "whole")
        out.append({"name": _clean(s.get("name"), f"Section {k + 1}"), "first": a, "last": b, "length": length})
    return grid, out


def loop_status(consistency, repeat, level_db=None):
    """One plain line for the musician. consistency: how much of the part's percussion is the
    repeating loop (the loop itself is made only of what repeats, so it always joins smoothly)."""
    if (level_db is not None and level_db < -50) or consistency < 0.2:
        return {"label": "none", "title": "No percussion loop in this part",
                "text": "The percussion here is played live and changes from bar to bar (or only the "
                        "drum kit plays), so there's no loop to take out. Choose another part."}
    if repeat == "seamless":
        return {"label": "good", "title": "Clean loop, repeats smoothly",
                "text": "The song's own percussion loop for this part, with no drums and nothing else in it."}
    return {"label": "check", "title": "Light loop",
            "text": "Only part of the percussion repeats here; the hits played live are left out, so "
                    "the loop is lighter than what you hear in the song."}


def beat_consistency(drums, start, bar, nbars):
    """How alike the loop's bars are: each bar's hits (below the hi-hats, as bar_features hears
    them) against the bar 1 and 2 bars later, the better of the two (a beat may take 2 bars to
    come round). 1 = the same beat throughout."""
    if nbars < 2:
        return 1.0
    times = [start + i * bar for i in range(nbars + 1)]
    a0 = max(0, int((start - 1) * SR))
    seg = drums[:, a0:int((times[-1] + 0.5) * SR)]
    f = bar_features(seg, seg, [t - a0 / SR for t in times])
    best = None
    for p in (1, 2):
        if nbars - p < 1:
            continue
        v = float(np.mean([np.dot(f[i][1], f[i + p][1]) for i in range(nbars - p)]))
        best = v if best is None else max(best, v)
    return round(best, 3)


def make_live_loops(out_dir, files, report, request, dest):
    """The song's own beat loop for each requested section, alone, ready for Ableton Live.
    request: {sections: [{name, start, end, length: "whole" | bars}], rate: 44100|48000,
    bits: 16|24}. The loop is the drum part as played, with the band's leak taken out (no_leak).
    Writes WAVs, metadata and one ZIP under `dest`; returns what was made."""
    out_dir, dest = Path(out_dir), Path(dest)
    rate = int(request.get("rate", 44100)) if int(request.get("rate", 44100)) in RATES else 44100
    bits = int(request.get("bits", 24)) if int(request.get("bits", 24)) in BITS else 24
    inst, drums = _load(out_dir, files, "instrumental"), _load(out_dir, files, "drums")
    perc = _load(out_dir, files, "percussion")        # the drums without kick, snare body, toms, crash
    if drums is None or float(np.sqrt(np.mean(drums ** 2))) < 1e-3:
        raise ValueError("This song has no drums or percussion, so there's no beat loop to take out.")
    if inst is None:
        inst = drums
    if perc is None:
        perc = drums
    n = min(inst.shape[1], drums.shape[1], perc.shape[1])
    inst, drums, perc = inst[:, :n], drums[:, :n], perc[:, :n]

    grid, plan = plan_sections(report, request.get("sections") or [])
    feats = bar_features(inst, drums, grid)
    on, step = _flux(_mono22(drums), hop=256)
    pmono = drums.mean(0)
    pulse = Pulse(drums)
    # everything the song plays besides the drums, from its own separated parts (for leak removal)
    rest = inst - drums
    voc = _load(out_dir, files, "vocals")
    if voc is not None:
        rest[:, :min(n, voc.shape[1])] += voc[:, :n]
    rest = rest + (drums - perc)          # the drum kit counts as "not the loop" too
    bpb = 2 if report.get("meter") == 2 else int(report.get("meter") or 4)
    song_bpm = float(report.get("bpm") or 0) or 100.0
    song = _clean(report.get("title") or request.get("title") or "Song", "Song")
    root = f"{song} Live Loops"
    # the loop's bar over the whole song: the fallback for a part where it barely repeats
    song_P = loop_period(perc, 0.0, n / SR, 60 * bpb / song_bpm, bpb)
    loops = []
    for k, sec in enumerate(plan):
        first, last = sec["first"], sec["last"]
        # what repeats in this part's percussion, bar line to bar line, over the whole part
        guess_bpm = local_tempo(on, step, grid[first], grid[last], song_bpm, bpb) or song_bpm
        spread = tempo_spread(on, step, grid[first], grid[last], song_bpm, bpb)
        moving = bool(spread) and spread[1] / spread[0] > 1.04
        P = None if moving else (loop_period(perc, grid[first], grid[last], 60 * bpb / guess_bpm, bpb) or song_P)
        if P:                                            # the loop's own exact bar
            anchor = bar_one(drums, grid[first], grid[last], P)
            anchor = max(0.0, snap(anchor, on, step))
            nb = max(1, int((grid[last] - anchor) / P + 0.25))
            bars_here = [anchor + k * P for k in range(nb + 1)]
        else:
            bars_here = even_bars([snap(grid[i], on, step) for i in range(first, last + 1)])
        sec_first = first
        cycle, _ = choose_cycle(perc, bars_here)
        if sec["length"] == "whole" and (last - first) % cycle:
            cycle = 1
        starts = bars_here[:-1:cycle]
        clen = float(np.median(np.diff(bars_here))) * cycle
        sa, sb = int(max(0.0, bars_here[0] - 1.0) * SR), min(n, int((bars_here[-1] + 1.0) * SR))
        loopy, share = repeating_percussion(perc[:, sa:sb], [t - sa / SR for t in starts], clen)
        nbh = len(bars_here) - 1
        bar_share = np.repeat(share, cycle)[:nbh]
        i0, want = 0, nbh - nbh % cycle if nbh >= cycle else nbh
        if sec["length"] != "whole":
            want = max(1, int(sec["length"]))
            if want % cycle:
                want = max(cycle, want - want % cycle)
            if nbh > want:                     # the stretch of the part where the loop runs most cleanly
                i0 = max(range(0, nbh - want + 1, cycle), key=lambda i: float(np.mean(bar_share[i:i + want])) - 1e-6 * i)
            want = min(want, nbh)
        loop_share = float(np.mean(bar_share[i0:i0 + want])) if want else 0.0
        first = min(sec_first + i0, len(grid) - 1)
        last = min(first + want, len(grid) - 1)
        start = max(0.0, snap(grid[first], on, step))
        tempo_here = None if P else local_tempo(on, step, grid[first], grid[last], song_bpm, bpb)
        nominal = grid[last] - grid[first]
        if tempo_here:
            bar_len = 60 * bpb / tempo_here
            nbars = max(1, int(round(nominal / bar_len)))
            start = fit_start(on, step, start, bar_len / bpb, nbars * bpb)
            # the start where its first hit begins; the end exactly whole bars later at the measured
            # tempo (a player's last hit may land a few ms off, a loop for Ableton must not)
            s2 = attack(pmono, start)
            if abs(s2 - start) < 0.02:
                start = s2
            bar_len = bpb * refine_tempo(pmono, start, bar_len / bpb, nbars * bpb)
            end = start + nbars * bar_len
        elif P:                                          # bars of the loop's own exact length
            nbars = max(1, want)
            start = bars_here[i0]
            s2 = attack(perc.mean(0), start)
            if abs(s2 - start) < 0.02:
                start = s2
            end = start + nbars * P
        else:
            nbars = last - first
            end = snap(grid[last], on, step) if last < len(grid) - 1 else grid[last]
        end = min(end, n / SR)
        bar = (end - start) / nbars

        # the drum part of these bars, from a little before the start (for the seam), with the band's
        # leak taken out
        pre = min(start, 0.05)
        a1 = int(round((start - pre) * SR))
        a2 = min(n, int(round(end * SR)) + int(0.05 * SR))
        part = np.zeros((perc.shape[0], a2 - a1), np.float32)
        lo, hi = max(a1, sa), min(a2, sb)
        part[:, lo - a1:hi - a1] = loopy[:, lo - sa:hi - sa]
        clean = no_leak(part, rest[:, a1:a2])
        full = np.zeros((drums.shape[0], n), np.float32)
        full[:, a1:a1 + clean.shape[1]] = clean
        y = cut_loop(full, start, end)
        level = 20 * np.log10(float(np.sqrt(np.mean(y ** 2))) + 1e-9)
        peak = float(np.abs(y).max())
        gain = (10 ** (-1 / 20)) / peak if peak > 1e-4 else 1.0   # up to -1 dB peak: a level change only
        y = y * gain

        facts = section_facts(report, start, end)
        facts["bars"] = nbars
        facts["start_sample"], facts["end_sample"] = int(round(start * SR)), int(round(end * SR))
        facts["bpm"] = round(60 * bpb * nbars / (end - start), 2)
        dev = grid_fit(on, step, start, (end - start) / (nbars * bpb), nbars * bpb)
        spread = tempo_spread(on, step, start, end, song_bpm, bpb)
        facts["bpm_range"] = spread
        facts["steady"] = bool(P) or (dev is not None and dev < 0.02 and (spread is None or spread[1] / spread[0] < 1.025))
        if P:                                        # one exact bar length all through, by construction
            facts["bpm_range"] = None
        facts["grid_ms"] = round(dev * 1000, 1) if dev is not None else None
        # how much of this part's percussion is the repeating loop (1 = all of it): a loop made of
        # what repeats joins smoothly by itself, so this one number says how well it will loop
        consistency = round(loop_share, 3)
        score = {"harmony": consistency, "rhythm": consistency}
        if consistency >= 0.4:
            rl, rtext = "seamless", "The loop repeats the same in every bar: it plays on naturally."
        elif consistency >= 0.2:
            rl, rtext = "close", "Only part of the percussion repeats here; the rest is played live and left out."
        else:
            rl, rtext = "changes", "Almost nothing in the percussion repeats here."
        tempo = f"{facts['bpm']:g} BPM" if facts["steady"] else f"about {facts['bpm']:.0f} BPM"
        fname = f"{k + 1:02d} {sec['name']} loop - {tempo} - {nbars} bars.wav"
        rel = Path(root) / "Loops" / fname
        write_wav(dest / rel, y, rate, bits)
        loops.append({"name": sec["name"], **facts, "bar_from": first + 1, "bar_to": last,
                      "gain_db": round(20 * float(np.log10(gain)), 1),
                      "repeat": {"score": score, "label": rl, "text": rtext},
                      "consistency": consistency,
                      "level_db": round(level, 1), "cycle_bars": cycle,
                      "status": loop_status(consistency, rl, level), "files": {"loop": str(rel)}})

    meta = {"song": song, "sample_rate": rate, "bit_depth": bits,
            "song_tempo_steady": bool(report.get("steady_tempo")), "notes": [], "loops": loops}
    md = dest / root / "Metadata"
    md.mkdir(parents=True, exist_ok=True)
    (md / "section_information.json").write_text(json.dumps(meta, indent=2))
    lines = [f"{song}: live loops", f"{rate} Hz, {bits}-bit WAV", ""]
    for e in loops:
        t = (f"{e['bpm']:g} BPM, steady" if e["steady"] else
             f"{e['bpm']:g} BPM on average, the band moves" + (f" between {e['bpm_range'][0]:g} and {e['bpm_range'][1]:g}" if e["bpm_range"] else ""))
        ts = e["time_signature"] or "time signature not certain"
        lines.append(f"{e['name']}: {t}, {e['bars']} bars, {ts}, {e['start']:.2f} s to {e['end']:.2f} s in the song")
    (md / "tempo.txt").write_text("\n".join(lines) + "\n")
    (dest / root / "Using these loops in Ableton Live.txt").write_text(ABLETON_GUIDE)
    zpath = dest / f"{root}.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_STORED) as z:
        for p in sorted((dest / root).rglob("*")):
            if p.is_file():
                z.write(p, str(p.relative_to(dest)))
    return {**meta, "zip": zpath.name, "root": root}


ABLETON_GUIDE = """Using these loops in Ableton Live

Every loop starts on the first beat of a bar and lasts a whole number of bars. The tempo in each
file name was measured from that loop's own beats.

1. Drag a loop into a clip slot in Session View.
2. In the clip's Sample box, make sure Warp is on and Loop is on.
3. If Live guesses the tempo wrong, type the BPM from the file name into the clip's Seg. BPM
   box, or right-click the first beat in the waveform and choose "Warp From Here (Straight)".
4. Set the Launch mode you like (Trigger, Toggle) and quantize launches to 1 Bar.
5. Loops named "about ... BPM" come from a part of the song where the band speeds up or slows
   down; the number is their average. Warp them by hand (a marker on each bar's first beat), or
   turn Warp off and play them as recorded at that tempo.

No Ableton project file is included: these are standard WAV files that any player or DAW opens.
"""
