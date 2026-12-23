"""Full job: song in -> stems, the song's own percussion loop (full length), click."""
import json
import os
import shutil
import threading
import time
from pathlib import Path

import numpy as np

from concurrent.futures import ThreadPoolExecutor
from .audio import SR, load_audio, save_wav, save_mp3_preview, save_stream, to_mono
from . import rhythm, click

STEM_NAMES = ("vocals", "instrumental", "drums", "bass", "guitar", "piano", "other")


def _loudness_match(x, target_db=-18.0, peak=0.95):
    """Bring the loop to a usable level (it comes out of separation very quiet)."""
    r = float(np.sqrt(np.mean(x ** 2)))
    if r < 1e-6:
        return x
    y = x * (10 ** (target_db / 20) / r)
    pk = float(np.abs(y).max())
    return (y * (peak / pk) if pk > peak else y).astype(np.float32)


def process(song_path, out_dir, stems=None, quality="high", progress=lambda stage, pct: None):
    t_start = time.time()
    timings, mark = {}, [None, t_start]          # seconds per stage, kept in the report (cost per stage)
    outer = progress

    def progress(stage, pct):
        now = time.time()
        if stage != mark[0]:
            if mark[0] is not None:
                timings[mark[0]] = round(timings.get(mark[0], 0) + now - mark[1], 2)
            mark[0], mark[1] = stage, now
        outer(stage, pct)
    out = Path(out_dir)
    for sub in ("stems", "loop", "click"):
        shutil.rmtree(out / sub, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    warnings, files = [], {}

    progress("loading", 2)
    mix = load_audio(song_path)
    duration = mix.shape[1] / SR
    if duration < 10:
        raise ValueError("The song is shorter than 10 seconds.")
    if duration > 15 * 60:
        raise ValueError("Songs longer than 15 minutes aren't supported.")

    # 1. separation (the estimate moves the progress bar; separation reports nothing itself)
    if stems is None:
        from .separate import separate
        progress("separating", 5)
        done = threading.Event()
        est = duration * (0.15 if quality == "high" else (3.0 if os.environ.get("STEMLOOP_LOOP") == "1" else 1.7))

        real = {"stage": None, "pct": 5}

        def sep_progress(stage, pct):
            real["stage"], real["pct"] = stage, pct
            progress(stage, pct)

        def tick():
            t0 = time.time()
            while not done.wait(3):
                try:
                    if real["stage"] is None:  # until the separator reports its own stage
                        progress("separating", 5 + int(33 * min(0.95, (time.time() - t0) / max(est * 0.6, 1))))
                    else:  # heartbeat: long stages still show the job is alive
                        progress(real["stage"], real["pct"])
                except Exception:  # a failed status write must never stop the updates
                    pass

        threading.Thread(target=tick, daemon=True).start()
        try:
            stems = separate(mix, SR, quality=quality, progress=sep_progress)
        finally:
            done.set()
    from .separate import stem_presence
    from .cleanup import silence_gaps
    stems = silence_gaps(stems, SR)      # parts go quiet when they rest: no background when soloed
    basic = quality == "basic" or bool(stems.pop("_basic", False))
    presence = stem_presence(stems)
    keep = ("vocals", "instrumental") if basic else STEM_NAMES      # free songs: vocals and the rest

    progress("saving stems", 60)
    stem_peaks = {}
    for name in keep:
        if name in stems:  # a small waveform outline for the app (64 bars, shared scale)
            env = np.abs(stems[name]).max(0) if stems[name].ndim == 2 else np.abs(stems[name])
            stem_peaks[name] = np.array([float(b.max()) if b.size else 0.0 for b in np.array_split(env, 64)])
    top = max([v.max() for v in stem_peaks.values()] + [1e-9])
    stem_peaks = {k: [round(float(x), 3) for x in (v / top) ** 0.6] for k, v in stem_peaks.items()}
    # full-quality FLAC + 320k MP3 for downloads, light AAC for listening; encoded in parallel
    def encode(name):
        p = save_wav(out / "stems" / f"{name}.flac", stems[name])
        return name, p, save_mp3_preview(p, "320k"), save_stream(p, 128)
    # saving the parts and analysing the music don't depend on each other: they run at the same time
    # (the encoders are ffmpeg processes, so they don't hold up the analysis)
    t_enc = time.time()
    enc_pool = ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 2))
    encoded = enc_pool.map(encode, [n for n in keep if n in stems])

    # 2. tempo and bars (for the click)
    progress("finding the tempo", 70)
    drums_mono = to_mono(stems["drums"])
    has_drums = presence.get("drums", 0) > 0.06 and np.sqrt(np.mean(drums_mono ** 2)) > 0.005
    harmonic = to_mono(stems["other"]) if "other" in stems else None
    bass = to_mono(stems["bass"]) if "bass" in stems else None
    mix_wav = save_wav(out / "_mix_for_beats.wav", mix)
    rh = rhythm.analyze(mix_wav, drums_mono if has_drums else to_mono(mix), SR, harmonic, bass)
    Path(mix_wav).unlink(missing_ok=True)
    bpm, meter, steady = rh["bpm"], rh["meter"], rh["steady_tempo"]
    from .keys import detect_key
    harm = sum(to_mono(stems[k]) for k in ("other", "guitar", "piano") if k in stems)
    try:
        key = detect_key(harm, SR, bass) if not isinstance(harm, int) else None
    except Exception:
        key = None
    from .chords import detect_chords
    progress("finding the chords", 74)
    if basic:
        harm = 0                                   # chords, parts and the click are Unlimited features
    try:
        chords = detect_chords(harm, SR, rh["beats"], bass, key["key"] if key else None, duration) if not isinstance(harm, int) else []
    except Exception:
        chords = []
    from .sections import detect_sections
    try:
        import librosa
        ds = lambda x: librosa.resample(x, orig_sr=SR, target_sr=22050) if x is not None else None
        sections = detect_sections(ds(to_mono(mix)), ds(to_mono(stems["vocals"])) if "vocals" in stems else None,
                                   None if isinstance(harm, int) else ds(harm), 22050, rh["downbeats"], duration)
    except Exception:
        sections = []
    first_db = float(rh["downbeats"][0])
    if steady:
        bar_len = meter * 60.0 / bpm
        env = np.abs(to_mono(mix))
        hop = SR // 100
        frames = np.sqrt(np.convolve(env ** 2, np.ones(hop) / hop, mode="valid")[::hop])
        start = np.argmax(frames > 0.05 * frames.max()) / 100.0
        while first_db - bar_len >= start - 0.1:
            first_db -= bar_len

    progress("making the click", 80)
    sc = click.song_click(rh["beats"], rh["downbeats"], bpm, meter, steady, duration, SR)
    if not basic:
        files["click_song"] = save_wav(out / "click" / "click.flac", sc)
        files["click_song_mp3"] = save_mp3_preview(files["click_song"], "192k")
        files["click_song_play"] = save_stream(files["click_song"], 64)

    # 3. the loop, full song length, with and without click
    progress("finishing the loop", 88)
    loop = stems.get("loop")
    loop_level = 0.0
    loop_peaks = []
    if loop is not None:
        loop_level = float(np.sqrt(np.mean(loop ** 2)))
        loop = _loudness_match(loop)
        files["loop"] = save_wav(out / "loop" / "loop.flac", loop)
        env = np.abs(loop).max(0)
        bins = np.array_split(env, 48)
        pk = np.array([float(b.max()) if b.size else 0.0 for b in bins])
        loop_peaks = [round(float(v), 3) for v in (pk / (pk.max() + 1e-9)) ** 0.6]
        files["loop_mp3"] = save_mp3_preview(files["loop"], "320k")
        m = min(loop.shape[1], sc.shape[1])
        with_click = loop.copy()
        with_click[:, :m] += 0.5 * sc[:, :m]
        pk = float(np.abs(with_click).max())
        if pk > 0.98:
            with_click *= 0.98 / pk
        wc = save_wav(out / "loop" / "loop_click.flac", with_click)
        files["loop_click_mp3"] = save_mp3_preview(wc, "320k")
        Path(wc).unlink(missing_ok=True)
    if loop is not None and loop_level < 1e-4:
        warnings.append("This song has little or no percussion loop, so the loop file is very quiet or empty.")
    if not steady:
        warnings.append("The band's tempo moves in this song, so the click follows the band's own timing.")

    progress("saving stems", 92)
    for name, p, mp3, m4a in encoded:              # wait for the parts to finish saving
        files[f"stem_{name}"], files[f"stem_{name}_mp3"], files[f"stem_{name}_play"] = p, mp3, m4a
    enc_pool.shutdown()
    timings["saving parts (alongside analysis)"] = round(time.time() - t_enc, 2)
    progress("done", 99)
    report = {
        "duration_seconds": round(duration, 2),
        "bpm": round(bpm, 2), "bpm_half": rh["bpm_half"], "bpm_double": rh["bpm_double"],
        "time_signature": "6/8" if meter == 2 else f"{meter}/4", "steady_tempo": steady,
        "tempo_drift_ms": rh["tempo_drift_ms"], "first_downbeat": round(first_db, 3),
        "beat_tracker": rh["method"], "stem_levels": presence, "loop_peaks": loop_peaks, "stem_peaks": stem_peaks,
        "key": key["key"] if key else None, "key_confidence": key["confidence"] if key else None,
        "beats": [round(float(b), 3) for b in rh["beats"]], "downbeats": [round(float(b), 3) for b in rh["downbeats"]],
        "meter": meter, "chords": chords, "sections": [] if basic else sections, "tier": "basic" if basic else "full",
        "warnings": warnings, "processing_seconds": round(time.time() - t_start, 1), "timings": timings,
        "files": {k: str(Path(v).relative_to(out)) for k, v in files.items()},
    }
    (out / "report.json").write_text(json.dumps(report, indent=2))
    progress("done", 100)
    return report
