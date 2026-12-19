"""Clean the extracted percussion loop: no voice, no instruments, no kit, no haze.

1. Bleed suppression: a soft spectral mask that keeps each time-frequency point only
   where the loop is clearly louder than everything else that was separated from the
   song (vocals, bass, other instruments, kick, snare, crash). Leaked voice, keys and
   kit hits sit under those references and get pulled down.
2. Gate: between hits, the remaining low-level haze is faded out (fast attack so the
   hits keep their snap, smooth release so their natural ring survives).
"""
import numpy as np
import librosa

N_FFT, HOP = 2048, 512


def _stft(x):
    return np.stack([librosa.stft(c, n_fft=N_FFT, hop_length=HOP) for c in np.atleast_2d(x)])


def _istft(X, n):
    return np.stack([librosa.istft(c, hop_length=HOP, length=n) for c in X]).astype(np.float32)


def suppress_bleed(loop, refs, strength=2.0, floor=0.04):
    """loop: (2, n). refs: list of (2, n) arrays that are NOT part of the loop."""
    n = loop.shape[1]
    L = _stft(loop)
    R = sum(np.abs(_stft(r[:, :n])) ** 2 for r in refs)
    P = np.abs(L) ** 2
    # smooth the reference a little in time so short leaks are caught too
    from scipy.ndimage import uniform_filter1d
    R = uniform_filter1d(R, size=3, axis=-1)
    mask = P / (P + strength * R + 1e-12)
    mask = np.maximum(mask ** 1.5, floor)
    return _istft(L * mask, n)


def gate(x, sr, threshold_db=-38.0, attack_ms=1.5, release_ms=90.0, depth_db=-60.0):
    """Downward gate relative to the loop's own peaks."""
    env = np.abs(x).max(0)
    # peak-hold envelope over 5 ms windows
    w = max(1, int(sr * 0.005))
    from scipy.ndimage import maximum_filter1d
    env = maximum_filter1d(env, size=w)
    ref = np.percentile(env[env > 0], 99.5) if np.any(env > 0) else 1.0
    lvl = 20 * np.log10(env / (ref + 1e-12) + 1e-12)
    target = np.where(lvl > threshold_db, 1.0, 10 ** (depth_db / 20)).astype(np.float32)
    # opens instantly on a hit, closes smoothly (one-pole release)
    from scipy.signal import lfilter
    r = np.exp(-1.0 / (sr * release_ms / 1000))
    rel = lfilter([1 - r], [1, -r], target)
    g = np.maximum(target, rel).astype(np.float32)
    # tiny attack smoothing avoids clicks when the gate opens
    k = max(1, int(sr * attack_ms / 1000))
    g = np.convolve(g, np.ones(k) / k, mode="same").astype(np.float32)
    return (x * g).astype(np.float32)


def noise_report(x, sr):
    """Numbers used to judge cleanliness: level between hits relative to the hits."""
    env = librosa.feature.rms(y=x.mean(0), frame_length=1024, hop_length=256)[0]
    db = 20 * np.log10(env + 1e-9)
    peak = np.percentile(db, 98)
    return {"between_hits_db": round(float(np.percentile(db, 20) - peak), 1),
            "quiet_floor_db": round(float(np.percentile(db, 5) - peak), 1)}


def clean_loop(loop, refs, sr):
    x = suppress_bleed(loop, refs)
    return gate(x, sr)
