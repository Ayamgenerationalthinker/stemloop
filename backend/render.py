"""Key changes and custom mixes, rendered with ffmpeg's Rubber Band pitch shifter.

render_pitch:  every part of the song moved up or down by N semitones (the click stays as it is),
               saved once per key under out/pitch/<n>/ so a second visit is instant.
render_export: the person's own mix (volumes, key, speed) as one MP3 to download.
"""
import hashlib
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PARTS = ("vocals", "drums", "bass", "guitar", "piano", "other")   # what the mixer plays
MIN_SPEED, MAX_SPEED = 0.5, 1.5


def ratio(semitones):
    return 2 ** (semitones / 12)


def _shift(semitones, speed=1.0, vocals=False):
    """Rubber Band filter: pitch and tempo apart; vocals keep their formants (no chipmunk voice)."""
    if semitones == 0 and abs(speed - 1) < 1e-6:
        return None
    opts = [f"pitch={ratio(semitones):.6f}", f"tempo={speed:.4f}", "pitchq=quality", "channels=together"]
    if vocals:
        opts.append("formant=preserved")
    # ffmpeg's Rubber Band filter mis-reads 32-bit integer input (how 24-bit FLAC decodes): hand it 16-bit.
    # The results are AAC and MP3, so nothing audible is lost.
    return "aformat=sample_fmts=s16,rubberband=" + ":".join(opts)


def check_semitones(n):
    n = int(n)
    if not -6 <= n <= 6:
        raise ValueError("Key changes go from 6 semitones down to 6 up.")
    return n


def pitch_dir(out_dir, n):
    return Path(out_dir) / "pitch" / f"{n:+d}"


def render_pitch(out_dir, files, n):
    """files: the report's {key: relative path}. Returns {"stem_<part>_mp3": relative path}."""
    n = check_semitones(n)
    out_dir = Path(out_dir)
    dest = pitch_dir(out_dir, n)
    dest.mkdir(parents=True, exist_ok=True)

    def one(part):
        src = files.get(f"stem_{part}") or files.get(f"stem_{part}_mp3")
        if not src:
            return None
        target = dest / f"{part}.m4a"          # for listening in the app: light AAC, like the originals
        if not target.is_file():
            tmp = dest / f"{part}.part.m4a"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out_dir / src), "-af", _shift(n, vocals=part == "vocals"),
                            "-c:a", "aac", "-b:a", "112k", "-movflags", "+faststart", str(tmp)], check=True, timeout=900)
            tmp.replace(target)
        return f"stem_{part}_play", str(target.relative_to(out_dir))

    with ThreadPoolExecutor(max_workers=6) as pool:
        done = [r for r in pool.map(one, PARTS) if r]
    return dict(done)


def export_id(gains, semitones, speed):
    blob = json.dumps({"g": {k: round(float(v), 3) for k, v in sorted(gains.items())},
                       "n": int(semitones), "s": round(float(speed), 3)}, sort_keys=True)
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
    inputs, chains = [], []
    for part, g in gains.items():
        if g <= 0.001:
            continue
        src = files.get("click_song" if part == "click" else f"stem_{part}") or files.get(
            "click_song_mp3" if part == "click" else f"stem_{part}_mp3")
        if not src:
            continue
        i = len(chains)
        inputs += ["-i", str(out_dir / src)]
        f = [f"volume={g:.4f}"]
        if part == "click":                       # the click keeps its sound, only its timing follows the speed
            if abs(speed - 1) > 1e-6:
                f.append(f"atempo={speed:.4f}")
        else:
            sh = _shift(n, speed, vocals=part == "vocals")
            if sh:
                f.append(sh)
        chains.append(f"[{i}:a]{','.join(f)}[a{i}]")
    if not inputs:
        raise ValueError("Nothing to export.")
    k = len(chains)
    graph = ";".join(chains) + ";" + "".join(f"[a{i}]" for i in range(k)) + \
        f"amix=inputs={k}:normalize=0:duration=longest,alimiter=limit=0.95:level=false[out]"
    tmp = target.with_suffix(".part.mp3")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-map", "[out]",
                    "-metadata", f"title={title}", "-b:a", "320k", str(tmp)], check=True, timeout=1200)
    tmp.replace(target)
    return str(target.relative_to(out_dir))
