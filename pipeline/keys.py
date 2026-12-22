"""The song's key (for example "G major"), from the harmonic parts.

Krumhansl-Kessler key profiles correlated against the song's average chroma, with the
chroma weighted by how loud each moment is. Bass is included because it marks the root.
"""
import numpy as np

NOTES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
# the way each key is normally written (Db major, not C# major; C# minor, not Db minor)
MAJOR_NAMES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
MINOR_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def detect_key(harmonic, sr, bass=None):
    """harmonic, bass: mono float arrays. Returns {"key", "tonic", "mode", "confidence"} or None."""
    import librosa
    y = harmonic if bass is None else harmonic + 0.6 * bass[: len(harmonic)]
    if len(y) < sr * 5 or np.sqrt(np.mean(y ** 2)) < 1e-4:
        return None
    y = librosa.resample(y.astype(np.float32), orig_sr=sr, target_sr=22050)
    chroma = librosa.feature.chroma_cqt(y=y, sr=22050, hop_length=2048)
    weight = chroma.sum(0)
    prof = (chroma * weight).sum(1)
    if prof.sum() <= 0:
        return None
    prof = prof / prof.sum()
    scores = []
    for mode, tmpl in (("major", MAJOR), ("minor", MINOR)):
        for t in range(12):
            scores.append((float(np.corrcoef(prof, np.roll(tmpl, t))[0, 1]), t, mode))
    scores.sort(reverse=True)
    best, second = scores[0], scores[1]
    tonic = (MINOR_NAMES if best[2] == "minor" else MAJOR_NAMES)[best[1]]
    name = tonic + (" minor" if best[2] == "minor" else " major")
    return {"key": name, "tonic": tonic, "mode": best[2],
            "confidence": round(max(0.0, min(1.0, (best[0] - second[0]) * 5 + best[0] * 0.5)), 2)}
