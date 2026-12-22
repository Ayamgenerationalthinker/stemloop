"""Find the parts of a song (intro, verse, chorus, ...) on the bar grid.

Bars are grouped into short phrases. A boundary goes where the music changes
most (sound, harmony, singing on/off). Parts that sound alike get the same
name, so a chorus that comes back is called Chorus again.
"""
import numpy as np


def _bar_grid(downbeats, duration):
    db = [float(b) for b in downbeats if 0 <= b < duration]
    if len(db) < 8:
        return None
    bars = np.array(db + [duration])
    if bars[0] > 1.0:
        bars = np.concatenate([[0.0], bars])
    else:
        bars[0] = 0.0
    return bars


def _feats(mix, vocals, harm, sr, bars):
    import librosa
    hop = 2048
    chroma = librosa.feature.chroma_cqt(y=harm, sr=sr, hop_length=hop) if harm is not None else None
    mfcc = librosa.feature.mfcc(y=mix, sr=sr, n_mfcc=13, hop_length=hop)
    rms = librosa.feature.rms(y=mix, hop_length=hop)[0]
    vrms = librosa.feature.rms(y=vocals, hop_length=hop)[0] if vocals is not None else np.zeros_like(rms)
    fr = librosa.time_to_frames(bars, sr=sr, hop_length=hop)
    out, sing, loud = [], [], []
    for a, b in zip(fr[:-1], fr[1:]):
        b = max(b, a + 1)
        parts = [mfcc[1:, a:b].mean(1) / 40.0]
        if chroma is not None:
            c = chroma[:, a:b].mean(1)
            parts.append(c / (np.linalg.norm(c) + 1e-9))
        out.append(np.concatenate(parts))
        r = float(rms[a:b].mean()) + 1e-9
        loud.append(r)
        sing.append(float(vrms[a:b].mean()) / r)
    return np.array(out), np.array(sing), np.array(loud)


def detect_sections(mix, vocals, harm, sr, downbeats, duration):
    """Return [{start, end, name, kind}] covering the whole song, or [] if too short."""
    bars = _bar_grid(downbeats, duration)
    if bars is None or duration < 40:
        return []
    F, sing, loud = _feats(mix, vocals, harm, sr, bars)
    nb = len(F)
    bar_len = float(np.median(np.diff(bars)))
    ph = 4 if bar_len >= 1.4 else 8              # a phrase is about 6-12 s
    ph = max(2, min(ph, nb // 4))
    starts = list(range(0, nb, ph))
    P = np.array([F[s:s + ph].mean(0) for s in starts])
    S = np.array([sing[s:s + ph].mean() for s in starts])
    L = np.array([loud[s:s + ph].mean() for s in starts])
    n = len(P)
    if n < 3:
        return []
    voiced = S > max(0.18, 0.35 * float(np.percentile(S, 90)))

    # change score between phrase i-1 and i, looking two phrases each side
    Pn = (P - P.mean(0)) / (P.std(0) + 1e-6)
    score = np.zeros(n)
    for i in range(1, n):
        a = Pn[max(0, i - 2):i].mean(0)
        b = Pn[i:min(n, i + 2)].mean(0)
        score[i] = np.linalg.norm(a - b) / np.sqrt(P.shape[1])
        if voiced[i] != voiced[i - 1]:
            score[i] += 0.6
        score[i] += 0.8 * abs(np.log(L[i] / L[i - 1]))
    # a boundary is a local peak of change that stands out from the song's usual change
    body = score[1:n - 1] if n > 4 else score[1:]
    thr = float(np.percentile(body, 50) + 0.25 * (np.percentile(body, 90) - np.percentile(body, 50)))
    cuts = [0]
    for i in range(1, n):
        left = score[i - 1] if i > 1 else 0.0
        right = score[i + 1] if i + 1 < n else 0.0
        if score[i] < thr or score[i] < left or score[i] < right:
            continue
        if i == n - 1 and n > 4 and voiced[i] == voiced[i - 1]:
            continue                                   # a short tail is part of the last section
        if i - cuts[-1] < 2 and cuts[-1] != 0 and voiced[i] == voiced[i - 1]:
            continue
        cuts.append(i)
    cuts.append(n)

    segs = []
    for a, b in zip(cuts[:-1], cuts[1:]):
        segs.append({"a": a, "b": b, "f": P[a:b].mean(0), "voiced": bool(voiced[a:b].mean() > 0.5),
                     "loud": float(L[a:b].mean())})

    # group parts that sound alike (compared on the song's own scale)
    for s in segs:
        s["z"] = Pn[s["a"]:s["b"]].mean(0)
    groups = []
    for s in segs:
        best, bi = -1.0, -1
        for gi, g in enumerate(groups):
            if g["voiced"] != s["voiced"]:
                continue
            c = float(np.dot(g["z"], s["z"]) / (np.linalg.norm(g["z"]) * np.linalg.norm(s["z"]) + 1e-9))
            if c > best:
                best, bi = c, gi
        if bi >= 0 and best > 0.55:
            s["g"] = bi
            groups[bi]["n"] += 1
        else:
            s["g"] = len(groups)
            groups.append({"z": s["z"], "voiced": s["voiced"], "n": 1, "loud": s["loud"]})

    # names: the loudest sung group that comes back is the chorus
    sung = [i for i, g in enumerate(groups) if g["voiced"]]
    chorus = None
    rep = [i for i in sung if groups[i]["n"] > 1]
    if rep:
        chorus = max(rep, key=lambda i: groups[i]["loud"] * (1 + 0.15 * groups[i]["n"]))
        others = [groups[i]["loud"] for i in sung if i != chorus]
        if others and groups[chorus]["loud"] < 1.12 * float(np.mean(others)):
            chorus = None                              # nothing clearly stands out: don't guess names
    lettered = chorus is None and len(sung) > 1
    names = {}
    single = [i for i in sung if groups[i]["n"] == 1 and i != chorus]
    first_chorus = next((k for k, s in enumerate(segs) if s.get("g") == chorus), None)
    order = []
    for sg in segs:
        if sg["g"] in sung and sg["g"] not in order:
            order.append(sg["g"])
    for i in sung:
        if lettered:
            names[i] = f"Part {'ABCDEFGHIJ'[order.index(i)] if order.index(i) < 10 else order.index(i) + 1}"
        elif i == chorus:
            names[i] = "Chorus"
        elif groups[i]["n"] > 1 or chorus is None:
            names[i] = "Verse"
        else:
            # a one-off sung part after the chorus has come is the bridge; before it, a verse
            k = next(k for k, s in enumerate(segs) if s["g"] == i)
            names[i] = "Bridge" if first_chorus is not None and k > first_chorus and len(single) <= 2 \
                and i == max(single, key=lambda j: groups[j]["loud"]) else "Verse"
    count = {}
    out = []
    for k, s in enumerate(segs):
        short = (s["b"] - s["a"]) <= 2 and len(segs) > 3
        if not s["voiced"]:
            name = "Intro" if k == 0 else ("Outro" if k == len(segs) - 1 else "Instrumental")
        elif short and k == 0 and s["g"] != chorus:
            name = "Intro"
        elif short and k == len(segs) - 1 and s["g"] != chorus:
            name = "Outro"
        else:
            name = names[s["g"]]
        kind = "part" if name.startswith("Part") else name.lower()
        count[name] = count.get(name, 0) + 1
        out.append({"name": name, "kind": kind, "n": count[name],
                    "start": round(float(bars[starts[s["a"]]]), 3),
                    "end": round(float(bars[min(nb, starts[s["b"]] if s["b"] < n else nb)]), 3)})
    # number repeated names (Verse 1, Verse 2); leave one-offs plain
    for o in out:
        if count[o["name"]] > 1:
            o["name"] = f'{o["name"]} {o["n"]}'
        del o["n"]
    out[0]["start"] = 0.0
    out[-1]["end"] = round(float(duration), 3)
    return out
