"""Separate a long song faster: overlapping pieces processed at the same time, then joined.

plan_chunks: where to cut (pieces of about 70 s that overlap by 6 s).
stitch:      joins the separated pieces; in each overlap the two pieces cross-fade, so there is
             no audible seam (Demucs itself works the same way inside one run).
"""
import numpy as np

CHUNK_S, OVERLAP_S, MIN_SONG_S = 70.0, 6.0, 110.0


def plan_chunks(n, sr, chunk_s=CHUNK_S, overlap_s=OVERLAP_S, min_song_s=MIN_SONG_S):
    """[(start, end), ...] in samples. Short songs stay in one piece."""
    if n < min_song_s * sr:
        return [(0, n)]
    k = int(np.ceil((n / sr - overlap_s) / (chunk_s - overlap_s)))
    step = (n - overlap_s * sr) / k                      # even pieces, exactly covering the song
    out = []
    for i in range(k):
        a = int(round(i * step))
        b = n if i == k - 1 else int(round(i * step + step + overlap_s * sr))
        out.append((a, min(b, n)))
    return out


def stitch(pieces, n, sr, overlap_s=OVERLAP_S):
    """pieces: [(start, end, {stem: (2, end-start) array}), ...] -> {stem: (2, n) array}."""
    keys = sorted({k for _, _, st in pieces for k in st})
    out = {k: np.zeros((2, n), np.float32) for k in keys}
    weight = np.zeros(n, np.float32)
    ov = int(overlap_s * sr)
    for i, (a, b, st) in enumerate(pieces):
        L = b - a
        w = np.ones(L, np.float32)
        r = min(ov, L // 2)
        if i > 0:
            w[:r] = np.linspace(0, 1, r, dtype=np.float32)
        if i < len(pieces) - 1:
            w[L - r:] = np.linspace(1, 0, r, dtype=np.float32)
        weight[a:b] += w
        for k in keys:
            x = st.get(k)
            if x is not None:
                out[k][:, a:b] += x[:, :L] * w
    weight = np.maximum(weight, 1e-6)
    return {k: (v / weight).astype(np.float32) for k, v in out.items()}
