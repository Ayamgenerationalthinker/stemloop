"""Key changes, lead/backing vocals and custom mixes.

Key changes use Rubber Band's R3 ("finer") engine through its command-line tool: it keeps voices
natural (formants preserved, so no chipmunk or DJ-style voice) and keeps every part in time to
within about a millisecond. Drums have no key, so they are never pitch-shifted: their attack
stays sharp.

render_pitch:  every pitched part moved up or down by N semitones, saved once per key under
               out/pitch/<n>/ (a 24-bit FLAC for exports, a light AAC for listening).
render_voices: the vocals split into lead and backing vocals (a karaoke model, best on a GPU).
render_export: the person's own mix (volumes, key, speed) as one MP3 to download.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PARTS = ("vocals", "lead", "backing", "drums", "bass", "guitar", "piano", "other")   # what the mixer can play
VOICES = ("vocals", "lead", "backing")                # formants kept: the singer still sounds like the singer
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


def render_pitch(out_dir, files, n):
    """files: the report's {key: relative path}. Returns {"stem_<part>_play": relative path}.
    Drums are left out on purpose: the app keeps playing their original file."""
    n = check_semitones(n)
    out_dir = Path(out_dir)
    dest = pitch_dir(out_dir, n)
    dest.mkdir(parents=True, exist_ok=True)

    def one(part):
        src = _source(out_dir, files, part)
        if part in UNPITCHED or not src:
            return None
        flac, play = dest / f"{part}.flac", dest / f"{part}.m4a"
        if not flac.is_file():
            tmp = dest / f"{part}.part.flac"
            stretch(src, tmp, semitones=n, voice=part in VOICES)
            tmp.replace(flac)
        if not play.is_file():
            tmp = dest / f"{part}.part.m4a"
            _play(flac, tmp)
            tmp.replace(play)
        return f"stem_{part}_play", str(play.relative_to(out_dir))

    with ThreadPoolExecutor(max_workers=6) as pool:
        done = [r for r in pool.map(one, PARTS) if r]
    return dict(done)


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
            for w, f in ((lw, lead), (bw, backing)):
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
    two always add back up to the original vocals."""
    import numpy as np
    import soundfile as sf
    from audio_separator.separator import Separator
    sep = Separator(output_dir=str(folder), model_file_dir="/models", output_format="WAV")
    sep.load_model(KARAOKE_MODEL)
    outs = [Path(folder) / Path(o).name for o in sep.separate(str(wav))]
    lead_file = next(o for o in outs if "(Vocals)" in o.name)
    v, sr = sf.read(str(wav), dtype="float32")
    lead, _ = sf.read(str(lead_file), dtype="float32")
    n = min(len(v), len(lead))
    lead = lead[:n]
    backing = v[:n] - lead
    lw, bw = Path(folder) / "lead.wav", Path(folder) / "backing.wav"
    sf.write(str(lw), lead, sr, subtype="PCM_24")
    sf.write(str(bw), backing, sr, subtype="PCM_24")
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
        stretch(src, dest, semitones=semis, speed=speed, voice=part in VOICES)
        return part, g, dest

    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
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
