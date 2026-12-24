"""Key changes, lead/backing vocals and custom mixes.

Key changes use Rubber Band's R3 ("finer") engine through its command-line tool: it keeps voices
natural (formants preserved, so no chipmunk or DJ-style voice) and keeps every part in time to
within about a millisecond. Drums have no key, so they are never pitch-shifted: their attack
stays sharp. For speed, every part is cut into ~20 s pieces at quiet moments and all pieces run at
once (one per processor), then join back with loudness-matched crossfades; tests check all 12
keys for the right note, a natural voice and timing across the joins.

render_pitch:  every pitched part moved up or down by N semitones, saved once per key under
               out/pitch/<n>/ (a 24-bit FLAC for exports, a light AAC for listening).
render_voices: the vocals split into lead and backing vocals (a karaoke model, best on a GPU).
render_export: the person's own mix (volumes, key, speed) as one MP3 to download.
"""
import os
import hashlib
import json
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

PARTS = ("vocals", "lead", "backing", "drums", "bass", "guitar", "piano", "other")   # what the mixer can play
VOICES = ("vocals", "lead", "backing")
# Formants are kept on every part that changes key, not only the vocals: the singer keeps their own
# voice, any voice that leaked into the keys or bass does not turn into a chipmunk, and instruments
# keep their tone (measured on Judikay at +6: the lead voice envelope moves 1.1 dB instead of 3.0 dB).
KEEP_FORMANTS = True
UNPITCHED = ("drums",)                                # no key: never shifted, only stretched for speed
MIN_SPEED, MAX_SPEED = 0.5, 1.5
PLAY_KBPS = 128
KARAOKE_MODEL = "mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt"


def ratio(semitones):
    return 2 ** (semitones / 12)


def check_semitones(n):
    n = int(n)
    if not -6 <= n <= 6:
        raise ValueError("Key changes go from 6 semitones down to 6 up.")
    return n


def pitch_dir(out_dir, n):
    return Path(out_dir) / "pitch" / f"{n:+d}"


def _source(out_dir, files, part):
    src = files.get(f"stem_{part}") or files.get(f"stem_{part}_mp3")
    return Path(out_dir) / src if src else None


def stretch(src, dest, semitones=0, speed=1.0, voice=False):
    """Rubber Band R3: change the key and/or the speed of one part, written as 24-bit audio."""
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "in.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-c:a", "pcm_s24le", str(wav)], check=True, timeout=600)
        cmd = ["rubberband", "-q", "-3"]
        if semitones:
            cmd += ["-p", str(semitones)]
        if abs(speed - 1) > 1e-6:
            cmd += ["-T", f"{speed:.4f}"]
        if voice and semitones:
            cmd += ["-F"]
        out = Path(tmp) / "out.wav"
        subprocess.run(cmd + [str(wav), str(out)], check=True, timeout=1800, capture_output=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out), "-c:a", "flac", "-sample_fmt", "s32", str(dest)],
                       check=True, timeout=600)


def _play(src, dest):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-c:a", "aac", "-b:a", f"{PLAY_KBPS}k",
                    "-movflags", "+faststart", str(dest)], check=True, timeout=600)


SEG_SEC = 20          # key changes run in pieces this long, all at once, then join seamlessly
PAD_SEC = 1.0         # each piece is shifted with this much song either side, so its edges sound settled
FADE = 4096           # samples (93 ms) of smooth crossfade where two pieces meet


def _pieces(x, sr):
    """Cut points near every SEG_SEC, each moved to the quietest moment within 3 s (a breath, a
    rest), where a join is least likely to be heard."""
    n = x.shape[1]
    seg, look, hop = int(SEG_SEC * sr), int(3 * sr), 1024
    if n <= seg + seg // 4:
        return [(0, n)]
    m = (x ** 2).mean(0)
    cuts = [0]
    for c in range(seg, n - seg // 4, seg):
        lo, hi = max(cuts[-1] + seg // 2, c - look), min(n - FADE, c + look)
        if hi - lo < hop:
            continue
        frames = m[lo:hi][: (hi - lo) // hop * hop].reshape(-1, hop).mean(1)
        cuts.append(lo + int(np.argmin(frames)) * hop + hop // 2)
    cuts.append(n)
    return list(zip(cuts[:-1], cuts[1:]))


def _rubberband(x, sr, semitones, voice):
    """Shift one piece (channels, samples) with Rubber Band R3; same length out as in."""
    import soundfile as sf
    with tempfile.TemporaryDirectory() as tmp:
        i, o = Path(tmp) / "i.wav", Path(tmp) / "o.wav"
        sf.write(str(i), x.T, sr, subtype="FLOAT")
        cmd = ["rubberband", "-q", "-3", "-p", str(semitones)] + (["-F"] if voice else [])
        subprocess.run(cmd + [str(i), str(o)], check=True, timeout=600, capture_output=True)
        y, _ = sf.read(str(o), dtype="float32", always_2d=True)
    y = y.T[:, : x.shape[1]]
    if y.shape[1] < x.shape[1]:
        y = np.pad(y, ((0, 0), (0, x.shape[1] - y.shape[1])))
    return y


def shift_parts(parts, semitones, sr=44100, workers=None):
    """Change the key of several parts at once. parts: {name: ((channels, samples), voice)}.
    Every part is cut into SEG_SEC pieces and all pieces of all parts run in parallel (one
    Rubber Band per processor), then each part is joined back with short crossfades. On a
    16-processor machine a 6-minute song with 7 parts takes a few seconds instead of a minute."""
    jobs = []
    for name, (x, voice) in parts.items():
        n = x.shape[1]
        for a, b in _pieces(x, sr):
            pad = int(PAD_SEC * sr)
            jobs.append((name, a, b, max(0, a - pad), min(n, b + pad), voice))

    def run(job):
        name, a, b, a0, b0, voice = job
        return _rubberband(parts[name][0][:, a0:b0], sr, semitones, voice)

    workers = workers or int(os.environ.get("STEMLOOP_RENDER_CPUS") or 0) or os.cpu_count() or 2
    with ThreadPoolExecutor(max_workers=workers) as pool:
        done = list(pool.map(run, jobs))
    out = {}
    for name, (x, _) in parts.items():
        pieces = [(j, y) for j, y in zip(jobs, done) if j[0] == name]
        y = np.zeros_like(x)
        half = FADE // 2
        for i, ((_, a, b, a0, _, _), z) in enumerate(pieces):
            y[:, a:b] = z[:, a - a0: b - a0]
            if i == 0:
                continue
            # join with the previous piece over [a - half, a + half]
            (_, pa, pb, pa0, _, _), pz = pieces[i - 1]
            k0, k1 = a - half, a + half
            prev, cur = pz[:, k0 - pa0: k1 - pa0], z[:, k0 - a0: k1 - a0]
            den = np.sqrt((prev ** 2).sum() * (cur ** 2).sum())
            r = float(np.clip((prev * cur).sum() / den, 0, 1)) if den > 0 else 1.0
            t = np.linspace(0, 1, k1 - k0, dtype=np.float32)
            fin, fout = np.sin(t * np.pi / 2) ** 2, np.cos(t * np.pi / 2) ** 2
            # steady loudness whether the two versions line up (r=1) or have drifted apart (r=0)
            norm = np.sqrt(fin ** 2 + fout ** 2 + 2 * r * fin * fout)
            y[:, k0:k1] = (prev * fout + cur * fin) / norm
        out[name] = y
    return out


def render_pitch(out_dir, files, n):
    """files: the report's {key: relative path}. Returns {"stem_<part>_play": relative path}.
    Drums are left out on purpose: the app keeps playing their original file."""
    import soundfile as sf
    n = check_semitones(n)
    out_dir = Path(out_dir)
    dest = pitch_dir(out_dir, n)
    dest.mkdir(parents=True, exist_ok=True)
    todo, sr = {}, 44100
    split = bool(_source(out_dir, files, "lead") and _source(out_dir, files, "backing"))
    for part in PARTS:
        src = _source(out_dir, files, part)
        if part in UNPITCHED or not src or (dest / f"{part}.flac").is_file():
            continue
        if part == "vocals" and split:      # the app plays lead + backing instead: don't shift twice
            continue
        x, sr = sf.read(str(src), dtype="float32", always_2d=True)
        todo[part] = (x.T, KEEP_FORMANTS or part in VOICES)
    if todo and n:
        shifted = shift_parts(todo, n, sr)

        def save(part):
            tmp = dest / f"{part}.part.flac"
            sf.write(str(tmp), np.clip(shifted[part], -1, 1).T, sr, subtype="PCM_24", format="FLAC")
            tmp.replace(dest / f"{part}.flac")
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(save, list(shifted)))

    def play(part):
        flac, m4a = dest / f"{part}.flac", dest / f"{part}.m4a"
        if not flac.is_file():
            return None
        if not m4a.is_file():
            tmp = dest / f"{part}.part.m4a"
            _play(flac, tmp)
            tmp.replace(m4a)
        return f"stem_{part}_play", str(m4a.relative_to(out_dir))

    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(r for r in pool.map(play, PARTS) if r)


def render_voices(out_dir, files, separate=None):
    """Split the vocals into lead and backing vocals. Returns the new file keys for the report.
    `separate(vocals_wav, folder) -> (lead_wav, backing_wav)` runs the model (swappable in tests)."""
    out_dir = Path(out_dir)
    stems = out_dir / "stems"
    lead, backing = stems / "lead.flac", stems / "backing.flac"
    if not (lead.is_file() and backing.is_file()):
        src = _source(out_dir, files, "vocals")
        if not src:
            raise ValueError("This song has no vocals to split.")
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "vocals.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-c:a", "pcm_s24le", str(wav)], check=True)
            lw, bw = (separate or _karaoke)(wav, Path(tmp))
            import soundfile as sf
            from pipeline.cleanup import gate
            for w, f in ((lw, lead), (bw, backing)):
                y, sr = sf.read(str(w), dtype="float32", always_2d=True)
                sf.write(str(w), gate(y.T, sr=sr).T, sr, subtype="FLOAT")   # silent while that voice rests
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(w), "-c:a", "flac", "-sample_fmt", "s32", str(f)], check=True)
    made = {"stem_lead": "stems/lead.flac", "stem_backing": "stems/backing.flac"}
    for part, f in (("lead", lead), ("backing", backing)):
        mp3, play = stems / f"{part}.mp3", stems / f"{part}.m4a"
        if not mp3.is_file():
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(f), "-b:a", "320k", str(mp3)], check=True)
        if not play.is_file():
            _play(f, play)
        made[f"stem_{part}_mp3"] = f"stems/{part}.mp3"
        made[f"stem_{part}_play"] = f"stems/{part}.m4a"
    return made


DRUMSEP_MODEL = "MDX23C-DrumSep-aufr33-jarredou.ckpt"     # kick, snare, toms, hh, ride, crash


def render_percussion(out_dir, files, separate=None):
    """The song's percussion loop sounds (bells, cowbells, shakers) without the drum kit, for live
    loops: the drum part split by a drum model, then liveloops.percussion_from_kit. Made once per
    song and kept. `separate(drums (channels, samples), sr) -> {piece: audio}` is swappable in tests."""
    import soundfile as sf
    from pipeline.liveloops import percussion_from_kit
    out_dir = Path(out_dir)
    dest = out_dir / "stems" / "percussion.flac"
    if not dest.is_file():
        src = _source(out_dir, files, "drums")
        if not src:
            raise ValueError("This song has no drums or percussion, so there's no beat loop to take out.")
        x, sr = sf.read(str(src), dtype="float32", always_2d=True)
        parts = (separate or _drumsep)(x.T, sr)
        perc = percussion_from_kit(parts)
        with tempfile.TemporaryDirectory() as tmp:
            w = Path(tmp) / "p.wav"
            sf.write(str(w), perc.T, sr, subtype="FLOAT")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(w), "-c:a", "flac", "-sample_fmt", "s32", str(dest)], check=True)
    play = out_dir / "stems" / "percussion.m4a"
    if not play.is_file():
        _play(dest, play)
    return {"stem_percussion": "stems/percussion.flac", "stem_percussion_play": "stems/percussion.m4a"}


def _drumsep(x, sr):
    from pipeline.separate import uvr_separate
    out = uvr_separate(x, sr, DRUMSEP_MODEL, "drumsep", model_dir=os.environ.get("STEMLOOP_MODEL_DIR", "/models"))
    parts = {}
    for name, y in out.items():
        for piece in ("kick", "snare", "toms", "hh", "ride", "crash"):
            if f"({piece})" in name:
                parts[piece] = y
    return parts


def _karaoke(wav, folder):
    """Lead vocals = the karaoke model's "vocals"; backing = everything else in the vocals, so the
    two always add back up to the original vocals (at the right level: see uvr_separate)."""
    import soundfile as sf
    from pipeline.separate import uvr_separate
    v, sr = sf.read(str(wav), dtype="float32", always_2d=True)
    out = uvr_separate(v.T, sr, KARAOKE_MODEL, "karaoke", model_dir=os.environ.get("STEMLOOP_MODEL_DIR", "/models"))
    lead = next(y for n, y in out.items() if "(vocals)" in n).T
    backing = v - lead
    lw, bw = Path(folder) / "lead.wav", Path(folder) / "backing.wav"
    sf.write(str(lw), lead, sr, subtype="FLOAT")
    sf.write(str(bw), backing, sr, subtype="FLOAT")
    return lw, bw


def export_id(gains, semitones, speed):
    blob = json.dumps({"g": {k: round(float(v), 3) for k, v in sorted(gains.items())},
                       "n": int(semitones), "s": round(float(speed), 3), "v": 2}, sort_keys=True)
    return hashlib.sha1(blob.encode()).hexdigest()[:16]


def check_export(gains, semitones, speed):
    check_semitones(semitones)
    speed = float(speed)
    if not MIN_SPEED <= speed <= MAX_SPEED:
        raise ValueError("Speed goes from 0.5x to 1.5x.")
    gains = {k: float(v) for k, v in (gains or {}).items() if k in PARTS + ("click",)}
    if not any(v > 0.001 for v in gains.values()):
        raise ValueError("Turn up at least one part to export.")
    if any(not 0 <= v <= 1.5 for v in gains.values()):
        raise ValueError("Bad volume.")
    return gains, int(semitones), speed


def render_export(out_dir, files, gains, semitones, speed, title="mix"):
    """One MP3 of the person's mix. Returns its path relative to out_dir."""
    gains, n, speed = check_export(gains, semitones, speed)
    out_dir = Path(out_dir)
    eid = export_id(gains, n, speed)
    target = out_dir / "exports" / f"{eid}.mp3"
    if target.is_file():
        return str(target.relative_to(out_dir))
    target.parent.mkdir(parents=True, exist_ok=True)
    work = target.parent / f"{eid}.work"
    work.mkdir(exist_ok=True)
    if n and abs(speed - 1) < 1e-6:
        render_pitch(out_dir, files, n)          # the fast way (all pieces at once); reused below

    def prepare(item):
        part, g = item
        if g <= 0.001:
            return None
        if part == "click":
            src = files.get("click_song") or files.get("click_song_mp3")
            return (part, g, out_dir / src) if src else None
        src = _source(out_dir, files, part)
        if not src:
            return None
        semis = 0 if part in UNPITCHED else n
        if semis == 0 and abs(speed - 1) < 1e-6:
            return part, g, src
        ready = pitch_dir(out_dir, n) / f"{part}.flac"        # already made for listening in this key
        if abs(speed - 1) < 1e-6 and ready.is_file():
            return part, g, ready
        dest = work / f"{part}.flac"
        stretch(src, dest, semitones=semis, speed=speed, voice=KEEP_FORMANTS or part in VOICES)
        return part, g, dest

    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            ready = [r for r in pool.map(prepare, gains.items()) if r]
        if not ready:
            raise ValueError("Nothing to export.")
        inputs, chains = [], []
        for i, (part, g, src) in enumerate(ready):
            inputs += ["-i", str(src)]
            f = [f"volume={g:.4f}"]
            if part == "click" and abs(speed - 1) > 1e-6:   # the click keeps its sound, only its timing follows
                f.append(f"atempo={speed:.4f}")
            chains.append(f"[{i}:a]{','.join(f)}[a{i}]")
        k = len(chains)
        graph = ";".join(chains) + ";" + "".join(f"[a{i}]" for i in range(k)) + \
            f"amix=inputs={k}:normalize=0:duration=longest,alimiter=limit=0.95:level=false[out]"
        tmp = target.with_suffix(".part.mp3")
        subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-map", "[out]",
                        "-metadata", f"title={title}", "-b:a", "320k", str(tmp)], check=True, timeout=1200)
        tmp.replace(target)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return str(target.relative_to(out_dir))
