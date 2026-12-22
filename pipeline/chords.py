"""Chords in time with the song (major and minor triads, like a "beginner" chord sheet).

1. Chroma (how much of each of the 12 notes sounds) from the harmonic parts, one value per beat.
2. Each beat is scored against the 24 major/minor chords; the bass note adds weight to the
   chord whose root it plays. Quiet beats can be "no chord" (N).
3. A Viterbi pass prefers staying on a chord, so short wobbles don't become chord changes.
4. Beats with the same chord are joined: [[start, end, "Am"], ...].
"""
import numpy as np

SHARPS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLATS = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
FLAT_KEYS = {"F", "Bb", "Eb", "Ab", "Db", "Gb"}            # major keys written with flats
FLAT_MINOR_KEYS = {"D", "G", "C", "F", "Bb", "Eb"}         # minor keys written with flats
SR = 22050
HOP = 512


def note_names(key=None):
    """Spell chords with flats in flat keys (Bb, Eb...), sharps otherwise."""
    if key:
        tonic, _, mode = key.partition(" ")
        if (mode == "minor" and tonic in FLAT_MINOR_KEYS) or (mode != "minor" and tonic in FLAT_KEYS):
            return FLATS
    return SHARPS


def _templates():
    T, names = [], []
    for quality, iv in (("", (0, 4, 7)), ("m", (0, 3, 7))):
        for r in range(12):
            t = np.zeros(12)
            t[r], t[(r + iv[1]) % 12], t[(r + iv[2]) % 12] = 1.0, 0.85, 0.8
            T.append(t / np.linalg.norm(t))
            names.append((r, quality))
    return np.array(T), names


def key_prior(key, names):
    """A small push toward the chords that belong to the song's key, so a stray note in a busy
    mix doesn't turn into an odd chord. Common borrowed chords (II, bVII, III major) get half."""
    pr = np.zeros(len(names))
    if not key:
        return pr
    tonic, _, mode = key.partition(" ")
    t = (SHARPS.index(tonic) if tonic in SHARPS else FLATS.index(tonic)) if (tonic in SHARPS or tonic in FLATS) else None
    if t is None:
        return pr
    if mode == "minor":
        home = {(0, "m"), (2, "m"), (3, ""), (5, "m"), (7, "m"), (7, ""), (8, ""), (10, "")}
        borrowed = {(5, ""), (0, "")}
    else:
        home = {(0, ""), (2, "m"), (4, "m"), (5, ""), (7, ""), (9, "m")}
        borrowed = {(2, ""), (10, ""), (4, ""), (5, "m"), (9, "")}
    for i, (r, q) in enumerate(names):
        iv = ((r - t) % 12, q)
        pr[i] = 0.05 if iv in home else 0.025 if iv in borrowed else 0.0
    return pr


STAY = 0.8        # how strongly a chord holds from one half-beat to the next (tuned in tests/test_chord_timing.py)
SCALE = 12.0


def detect_chords(harmonic, sr, beats, bass=None, key=None, duration=None):
    """harmonic, bass: mono arrays. beats: beat times in seconds. Returns [[start, end, name], ...]."""
    import librosa
    beats = np.asarray([b for b in beats if b >= 0], float)
    if len(beats) < 8 or harmonic is None or np.sqrt(np.mean(harmonic ** 2)) < 1e-4:
        return []
    y = librosa.resample(np.asarray(harmonic, np.float32), orig_sr=sr, target_sr=SR)
    dur = duration or len(y) / SR
    chroma = librosa.feature.chroma_cqt(y=y, sr=SR, hop_length=HOP, bins_per_octave=36)
    rms = librosa.feature.rms(y=y, hop_length=HOP)[0]
    n = chroma.shape[1]
    # half-beat steps: a chord that changes on the "and" (a push) or lasts one beat is caught on time
    mids = (beats[:-1] + beats[1:]) / 2
    grid = np.sort(np.concatenate([beats, mids]))
    frames = np.unique(np.clip(librosa.time_to_frames(grid, sr=SR, hop_length=HOP), 0, n - 1))
    # one column per half beat (median keeps passing notes out)
    edges = list(frames) + [n]
    def per_beat(X, agg):
        return np.stack([agg(X[:, a:max(b, a + 1)], axis=1) for a, b in zip(edges[:-1], edges[1:])], axis=1)
    C = per_beat(chroma, np.median)
    E = per_beat(rms[None, :], np.mean)[0]
    bounds = list(librosa.frames_to_time(frames, sr=SR, hop_length=HOP)) + [dur]
    if bass is not None and np.sqrt(np.mean(bass ** 2)) > 1e-4:
        yb = librosa.resample(np.asarray(bass, np.float32), orig_sr=sr, target_sr=SR)
        bc = librosa.feature.chroma_cqt(y=yb, sr=SR, hop_length=HOP, fmin=librosa.note_to_hz("C1"), n_octaves=4)
        bc = bc[:, :n] if bc.shape[1] >= n else np.pad(bc, ((0, 0), (0, n - bc.shape[1])))
        B = per_beat(bc, np.median)
        B = B / (B.max(0, keepdims=True) + 1e-9)
    else:
        B = None
    m = min(C.shape[1], len(E), len(bounds) - 1, B.shape[1] if B is not None else 10 ** 9)
    C, E = C[:, :m], E[:m]
    Cn = C / (np.linalg.norm(C, axis=0, keepdims=True) + 1e-9)

    T, names = _templates()
    S = T @ Cn                                              # (24, beats) cosine scores
    if B is not None:
        roots = np.array([r for r, _ in names])
        S = S + 0.18 * B[:m][roots, :]
    S = S + key_prior(key, names)[:, None]
    quiet = E < 0.12 * np.median(E[E > 0]) if np.any(E > 0) else np.ones(m, bool)
    N = np.where(quiet, 1.2, 0.35)                          # "no chord" wins only on quiet beats
    S = np.vstack([S, N[None, :]])

    # Viterbi: emissions from scores, strong preference for staying on the same chord
    logE = SCALE * S
    k = S.shape[0]
    stay, move = np.log(STAY), np.log((1 - STAY) / (k - 1))
    trans = np.full((k, k), move)
    np.fill_diagonal(trans, stay)
    D = logE[:, 0].copy()
    back = np.zeros((k, m), int)
    for t in range(1, m):
        cand = D[:, None] + trans
        back[:, t] = cand.argmax(0)
        D = cand.max(0) + logE[:, t]
    path = np.zeros(m, int)
    path[-1] = int(D.argmax())
    for t in range(m - 1, 0, -1):
        path[t - 1] = back[path[t], t]

    spell = note_names(key)
    label = lambda s: "N" if s == k - 1 else spell[names[s][0]] + names[s][1]
    out = []
    for i, s in enumerate(path):
        name = label(s)
        start, end = float(bounds[i]), float(bounds[i + 1])
        if out and out[-1][2] == name:
            out[-1][1] = round(end, 3)
        else:
            out.append([round(start, 3), round(end, 3), name])
    if out and out[0][0] > 0.05:                            # before the first beat
        out.insert(0, [0.0, out[0][0], "N"])
    return out
