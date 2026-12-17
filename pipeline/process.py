"""Full job: song in -> stems, the song's own drum loops, click tracks, report."""
import json
import time
from pathlib import Path

import numpy as np

from .audio import SR, load_audio, save_wav, save_mp3_preview, to_mono
from . import rhythm, loops, click


def process(song_path, out_dir, stems=None, quality="high", progress=lambda stage, pct: None):
    t_start = time.time()
    out = Path(out_dir)
    import shutil
    for sub in ("stems", "loops", "click", "percussion"):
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

    # 1. stems
    if stems is None:
        progress("separating stems", 5)
        from .separate import separate
        import threading
        # separation gives no progress of its own: move the bar along an estimate
        # (about 0.5x song length on CPU, 0.15x on GPU) so customers see it working
        done = threading.Event()
        est = duration * (0.15 if quality == "high" else 0.5)

        def tick():
            t0 = time.time()
            while not done.wait(3):
                frac = min(0.95, (time.time() - t0) / max(est, 1))
                progress("separating stems", 5 + int(50 * frac))

        threading.Thread(target=tick, daemon=True).start()
        try:
            stems = separate(mix, SR, quality=quality)
        finally:
            done.set()
    from .separate import stem_presence
    presence = stem_presence(stems)
    for name, audio in stems.items():
        p = save_wav(out / "stems" / f"{name}.flac", audio)
        files[f"stem_{name}"] = p
        files[f"stem_{name}_mp3"] = save_mp3_preview(p)
    progress("analysing rhythm", 60)

    drums = stems["drums"]
    drums_mono = to_mono(drums)
    has_drums = presence.get("drums", 0) > 0.06 and np.sqrt(np.mean(drums_mono ** 2)) > 0.005
    harmonic = sum(to_mono(stems[k]) for k in ("piano", "guitar", "other") if k in stems)
    bass = to_mono(stems["bass"]) if "bass" in stems else None

    # 2. tempo / beats / bars (analysed on drums; on the full mix if there are no drums)
    mix_wav = save_wav(out / "_mix_for_beats.wav", mix)  # beat tracker reads a wav reliably
    rh = rhythm.analyze(mix_wav, drums_mono if has_drums else to_mono(mix), SR, harmonic, bass)
    Path(mix_wav).unlink(missing_ok=True)
    bpm, meter, steady = rh["bpm"], rh["meter"], rh["steady_tempo"]
    if not steady:
        warnings.append(f"The tempo moves around (about {rh['tempo_drift_ms']} ms). This sounds like a live band, "
                        "so the song click follows the band's real timing and each loop keeps the tempo it was played at.")

    # 3. grooves -> loops
    grooves_out = []
    if not has_drums:
        warnings.append("No drums were detected in this song, so there is no drum loop to take out. "
                        "The tempo was estimated from the other instruments and may be half or double; "
                        "check it against the song.")
    else:
        progress("finding the groove", 70)
        grooves, ginfo = loops.find_grooves(drums_mono, SR, rh["downbeats"], max_grooves=1)
        if not grooves:
            warnings.append("The drums never settle into a repeating groove, so no loop was cut.")
        rhythm_section = drums + stems["bass"] if "bass" in stems else None
        for i, g in enumerate(grooves):
            name = "main" if i == 0 else f"alt{i}"
            loop, seam = loops.cut_loop(drums, SR, g["start_time"], g["bars"], meter, bpm, steady, g["end_time"])
            # with a drifting band each loop keeps the tempo it was played at
            loop_bpm = bpm if steady else g["bars"] * meter * 60.0 / (loop.shape[1] / SR)
            p = save_wav(out / "loops" / f"loop_{name}.wav", loop)
            files[f"loop_{name}"] = p
            files[f"loop_{name}_mp3"] = save_mp3_preview(p)
            pa = click.play_along(loop, g["bars"], meter, loop_bpm, SR)
            p2 = save_wav(out / "loops" / f"loop_{name}_play_along.wav", pa)
            files[f"loop_{name}_play_along"] = p2
            files[f"loop_{name}_play_along_mp3"] = save_mp3_preview(p2)
            if rhythm_section is not None:
                rs, _ = loops.cut_loop(rhythm_section, SR, g["start_time"], g["bars"], meter, bpm, steady, g["end_time"])
                files[f"loop_{name}_drums_bass"] = save_wav(out / "loops" / f"loop_{name}_drums_bass.wav", rs)
            if seam is not None and seam < 0.8:
                warnings.append(f"Loop '{name}' may have a small bump where it repeats (seam match {seam}).")
            grooves_out.append({
                "name": name, "bars": g["bars"], "start_time": round(g["start_time"], 3),
                "occurrences": g["occurrences"], "confidence": g["confidence"], "seam_match": seam,
                "bpm": round(loop_bpm, 2), "length_seconds": round(loop.shape[1] / SR, 4),
            })
        if grooves_out and grooves_out[0]["confidence"] < 0.35:
            warnings.append("The main loop has low confidence: the drums vary a lot, so check it by ear.")
        if presence.get("drums", 1) < 0.15:
            warnings.append("The drums are quiet in this mix, so the loop may contain some bleed from other instruments.")

    # 4. clicks
    progress("making click tracks", 90)
    sc = click.song_click(rh["beats"], rh["downbeats"], bpm, meter, steady, duration, SR)
    files["click_song"] = save_wav(out / "click" / "click_song.flac", sc)
    files["click_song_mp3"] = save_mp3_preview(files["click_song"])
    if grooves_out:
        lc = click.loop_click(grooves_out[0]["bars"], meter, grooves_out[0]["bpm"], SR)
        files["click_loop"] = save_wav(out / "click" / "click_loop.wav", lc)

    # first bar line at or after the music starts (the tracker can miss the first bars)
    first_db = float(rh["downbeats"][0])
    if steady:
        bar_len = meter * 60.0 / bpm
        env = np.abs(to_mono(mix))
        hop = SR // 100
        frames = np.sqrt(np.convolve(env ** 2, np.ones(hop) / hop, mode="valid")[::hop])
        start = np.argmax(frames > 0.05 * frames.max()) / 100.0
        while first_db - bar_len >= start - 0.1:
            first_db -= bar_len

    # percussion loops (congas, bells, shakers, claps) at the song's tempo, on its bar lines
    progress("building percussion loops", 92)
    from . import percussion
    bar_len = meter * 60.0 / bpm
    accents, swing = None, 0.0
    if has_drums and meter == 4:
        gstart = grooves_out[0]["start_time"] if grooves_out else float(rh["downbeats"][0])
        accents = percussion.song_accents(drums_mono, SR, gstart, bar_len, 2)
        swing = percussion.song_swing(drums_mono, SR, np.asarray(rh["downbeats"]), bar_len)
    order = percussion.recommend_styles(bpm, accents)
    perc_out = []
    pdb = np.asarray(rh["downbeats"], float)
    if steady:  # extend the bar grid back to the start of the music
        pdb = np.r_[np.arange(first_db, pdb[0] - 1e-3, bar_len) if first_db < pdb[0] else [], pdb]
    if meter != 4:
        order = []
        warnings.append("Percussion loops are made for songs in 4/4 for now; this song is in another time signature.")
    for i, style in enumerate(order):
        lp = percussion.loop(style, bpm, bars=2, swing=swing, accents=accents, seed=i + 1)
        k = f"perc_{style}"
        files[k] = save_wav(out / "percussion" / f"{k}_loop.wav", lp)
        full = percussion.full_song(style, pdb, duration, bpm, swing=swing, accents=accents, seed=i + 1)
        fw = save_wav(out / "percussion" / f"{k}_full.wav", full)
        files[k + "_full_mp3"] = save_mp3_preview(fw, "320k")
        clk = np.zeros_like(full)
        m = min(full.shape[1], sc.shape[1])
        clk[:, :m] = sc[:, :m]
        fwc = save_wav(out / "percussion" / f"{k}_full_click.wav", full + 0.55 * clk)
        files[k + "_full_click_mp3"] = save_mp3_preview(fwc, "320k")
        Path(fw).unlink(missing_ok=True)
        Path(fwc).unlink(missing_ok=True)
        perc_out.append({"style": style, "label": percussion.STYLES[style]["label"], "recommended": i == 0,
                         "bpm": round(bpm, 2), "bars": 2, "lanes": percussion.pattern_rows(style, accents)})

    # each loop repeated for the whole song, starting on the song's first bar line
    if steady:
        import soundfile as sf
        for g in grooves_out:
            y, _ = sf.read(str(out / "loops" / f"loop_{g['name']}.wav"), dtype="float32", always_2d=True)
            loop = y.T
            start = int(round(first_db * SR))
            total = mix.shape[1]
            reps = int(np.ceil((total - start) / loop.shape[1]))
            body = np.tile(loop, (1, reps))[:, : total - start]
            full = np.concatenate([np.zeros((2, start), np.float32), body], axis=1)
            fade = int(3 * SR)
            full[:, -fade:] *= np.linspace(1, 0, fade)
            k = f"loop_{g['name']}_full_song"
            files[k] = save_wav(out / "loops" / f"{k}.flac", full)
            files[k + "_mp3"] = save_mp3_preview(files[k])
            clk = np.zeros_like(full)
            m = min(full.shape[1], sc.shape[1])
            clk[:, :m] = sc[:, :m]
            withclick = full + 0.6 * clk
            files[k + "_click_mp3"] = save_mp3_preview(save_wav(out / "loops" / f"{k}_click.flac", withclick))

    report = {
        "duration_seconds": round(duration, 2),
        "bpm": round(bpm, 2), "bpm_half": rh["bpm_half"], "bpm_double": rh["bpm_double"],
        "time_signature": "6/8" if meter == 2 else f"{meter}/4", "steady_tempo": steady, "tempo_drift_ms": rh["tempo_drift_ms"],
        "first_downbeat": round(first_db, 3),
        "beat_tracker": rh["method"], "stem_levels": presence, "grooves": grooves_out,
        "percussion": perc_out, "swing": round(swing, 2),
        "warnings": warnings, "processing_seconds": round(time.time() - t_start, 1),
        "files": {k: str(Path(v).relative_to(out)) for k, v in files.items()},
    }
    (out / "report.json").write_text(json.dumps(report, indent=2))
    progress("done", 100)
    return report
