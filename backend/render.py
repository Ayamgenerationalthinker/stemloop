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


PITCH_VERSION = 2      # raise when key changes sound better: each song makes its keys again when next used


def pitch_dir(out_dir, n):
    return Path(out_dir) / "pitch" / f"v{PITCH_VERSION}" / f"{n:+d}"


# ---- the singer keeps their own voice -------------------------------------------------------------
# Rubber Band's formant option keeps a voice right going up, but going down it lets a high voice
# (most gospel leads and backing singers) slide toward a darker, different-sounding singer:
# measured on sung vowels at 150-450 Hz moved 2-6 semitones down, the harmonics ended 6.2 dB away
# from the same singer singing lower (9.4 dB at -5 for a 350 Hz voice), against 12 dB with no
# formant keeping at all. So after a key change DOWN, every moment of a voice part is given back
# the original's spectral envelope (its "true envelope": the curve over the harmonics, which is
# the singer's vowel and tone): 6.2 -> 3.2 dB. Going up it gained little and, on one voice model,
# cost a little, so key changes up keep Rubber Band's own result.
ENV_N, ENV_HOP, ENV_ORDER = 2048, 512, 26


def _frames(x, i0, i1):
    """Windowed frames i0..i1-1 of a mono signal (frame i starts at i*HOP - N/2)."""
    w = np.hanning(ENV_N).astype(np.float32)
    idx = np.arange(ENV_N)[None, :] + ENV_HOP * np.arange(i0, i1)[:, None] - ENV_N // 2
    ok = (idx >= 0) & (idx < len(x))
    return np.where(ok, x[np.clip(idx, 0, len(x) - 1)], 0).astype(np.float32) * w


def _true_env(mag, order=ENV_ORDER, iters=12):
    """Log envelope through the harmonic peaks of each frame (iterated cepstral smoothing)."""
    a = np.log(mag + 1e-7)
    v = a.copy()
    for _ in range(iters):
        c = np.fft.irfft(v, n=ENV_N, axis=1)
        c[:, order: ENV_N - order + 1] = 0
        env = np.fft.rfft(c, axis=1).real
        v = np.maximum(a, env)
    return env


def keep_voice(orig, shifted, limit_db=12.0, block=1024):
    """orig, shifted: (channels, samples), same timing. Returns shifted with the original's
    envelope (formants) restored, frame by frame; quiet moments are left alone."""
    n = shifted.shape[1]
    mo, ms = orig.mean(0)[:n], shifted.mean(0)
    if len(mo) < n:
        mo = np.pad(mo, (0, n - len(mo)))
    frames = n // ENV_HOP + 2
    lim = limit_db / 20 * np.log(10)
    w = np.hanning(ENV_N).astype(np.float32)
    out = np.zeros((shifted.shape[0], n + 3 * ENV_N), np.float32)
    norm = np.zeros(n + 3 * ENV_N, np.float32)
    # loudness reference for "quiet": the loudest frames of the part
    lv = np.log(np.convolve(mo ** 2, np.ones(ENV_N) / ENV_N, mode="same")[::ENV_HOP] + 1e-12)
    peak = float(np.percentile(lv, 99))
    for i0 in range(0, frames, block):
        i1 = min(frames, i0 + block)
        a0, a1 = max(0, i0 - 1), min(frames, i1 + 1)          # one frame either side for smoothing
        Xo, Xm = np.fft.rfft(_frames(mo, a0, a1), axis=1), np.fft.rfft(_frames(ms, a0, a1), axis=1)
        g = _true_env(np.abs(Xo)) - _true_env(np.abs(Xm))
        g = np.clip(g, -lim, lim)
        level = np.log((np.abs(Xo) ** 2).sum(1) / (w ** 2).sum() + 1e-12)
        g *= np.clip((level - (peak - 9.0)) / 4.0, 0, 1)[:, None]   # fades out 40-60 dB below the loudest
        gs = g.copy()
        gs[1:-1] = 0.25 * g[:-2] + 0.5 * g[1:-1] + 0.25 * g[2:]
        gain = np.exp(gs[i0 - a0: i0 - a0 + (i1 - i0)]).astype(np.float32)
        for c in range(shifted.shape[0]):
            X = np.fft.rfft(_frames(shifted[c], i0, i1), axis=1) * gain
            y = np.fft.irfft(X, n=ENV_N, axis=1).astype(np.float32) * w
            for k, f in enumerate(y):
                st = (i0 + k) * ENV_HOP            # frame start + N/2 offset in the padded buffer
                out[c, st: st + ENV_N] += f
        for k in range(i1 - i0):
            st = (i0 + k) * ENV_HOP
            norm[st: st + ENV_N] += w * w
    out = out[:, ENV_N // 2: ENV_N // 2 + n] / np.maximum(norm[ENV_N // 2: ENV_N // 2 + n], 1e-3)
    # same loudness as before the correction: only the tone of the voice changes
    out *= np.sqrt((shifted ** 2).mean() / max(float((out ** 2).mean()), 1e-12))
    return out.astype(np.float32)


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
        if voice == "singer" and semitones < 0:
            import soundfile as sf
            ref = wav
            if abs(speed - 1) > 1e-6:          # the original at the new speed, to line the two up
                ref = Path(tmp) / "ref.wav"
                subprocess.run(["rubberband", "-q", "-3", "-T", f"{speed:.4f}", str(wav), str(ref)],
                               check=True, timeout=1800, capture_output=True)
            x, sr = sf.read(str(ref), dtype="float32", always_2d=True)
            y, _ = sf.read(str(out), dtype="float32", always_2d=True)
            sf.write(str(out), np.clip(keep_voice(x.T, y.T), -1, 1).T, sr, subtype="FLOAT")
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
    """Shift one piece (channels, samples) with Rubber Band R3; same length out as in.
    voice: True keeps formants; "singer" also gives back the singer's own envelope (keep_voice)."""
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
    if voice == "singer" and semitones < 0:
        y = keep_voice(x, y)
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
    for old in (out_dir / "pitch").glob(f"*{n:+d}"):           # this key made the old way: no longer used
        if old.is_dir() and old.parent == out_dir / "pitch":
            shutil.rmtree(old, ignore_errors=True)
    todo, sr = {}, 44100
    split = bool(_source(out_dir, files, "lead") and _source(out_dir, files, "backing"))
    for part in PARTS:
        src = _source(out_dir, files, part)
        if part in UNPITCHED or not src or (dest / f"{part}.flac").is_file():
            continue
        if part == "vocals" and split:      # the app plays lead + backing instead: don't shift twice
            continue
        x, sr = sf.read(str(src), dtype="float32", always_2d=True)
        todo[part] = (x.T, "singer" if part in VOICES else KEEP_FORMANTS)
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
        stretch(src, dest, semitones=semis, speed=speed, voice="singer" if part in VOICES else KEEP_FORMANTS)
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


def remake_click(out_dir, report):
    """A song made before the better metronome: find its tempo and beats again from its drums part
    and make a new click (a few seconds on a CPU). Returns the report fields to update, or None
    when the song has no drums part or no click."""
    import soundfile as sf
    from pipeline import rhythm, click
    out_dir = Path(out_dir)
    files = report.get("files") or {}
    src = _source(out_dir, files, "drums")
    if not src or not ("click_song" in files or "click_song_play" in files):
        return None
    y, sr = sf.read(str(src), dtype="float32", always_2d=True)
    drums = y.mean(1)
    duration = float(report.get("duration_seconds") or len(drums) / sr)
    rh = rhythm.analyze(None, drums, sr)
    meter, steady = rh["meter"], rh["steady_tempo"]
    grid = steady and rh["method"] == "grid"
    first_db = float(rh["downbeats"][0])
    if grid:
        bar = meter * 60.0 / rh["bpm"]
        while first_db - bar >= 0:
            first_db -= bar
    sc = click.song_click(rh["beats"], rh["downbeats"], rh["bpm"], meter, grid, duration, 44100)
    d = out_dir / "click"
    d.mkdir(parents=True, exist_ok=True)
    flac = d / f"click_v{click.CLICK_VERSION}.flac"
    data = sc.T
    peak = float(np.abs(data).max()) if data.size else 0.0
    if peak > 0.999:
        data = data * (0.999 / peak)
    sf.write(str(flac), data, 44100, subtype="PCM_24")
    mp3, m4a = flac.with_suffix(".mp3"), flac.with_suffix(".m4a")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(flac), "-b:a", "192k", str(mp3)], check=True, timeout=600)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(flac), "-c:a", "aac", "-b:a", "64k",
                    "-movflags", "+faststart", str(m4a)], check=True, timeout=600)
    for z in out_dir.glob("*.zip"):                 # downloads made with the old click
        z.unlink(missing_ok=True)
    rel = lambda p: str(p.relative_to(out_dir))
    return {
        "bpm": round(rh["bpm"], 2), "bpm_half": rh["bpm_half"], "bpm_double": rh["bpm_double"],
        "time_signature": "6/8" if meter == 2 else f"{meter}/4", "steady_tempo": steady,
        "tempo_drift_ms": rh["tempo_drift_ms"], "first_downbeat": round(first_db, 3),
        "beat_tracker": rh["method"], "meter": meter, "click_v": click.CLICK_VERSION,
        "beats": [round(float(b), 3) for b in rh["beats"]],
        "downbeats": [round(float(b), 3) for b in rh["downbeats"]],
        "files": {**files, "click_song": rel(flac), "click_song_mp3": rel(mp3), "click_song_play": rel(m4a)},
    }
