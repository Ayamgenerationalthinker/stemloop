"""Percussion loops for church musicians: congas, bells, shakers, claps, claves.

No drum kit: this is the groove a drummer plays along with (like the "Ghana praise loops",
"gospel highlife loops" and "reggae loops" musicians use on stage). Each loop is played
at the song's exact tempo, on the song's own bar lines, with:
  * a style pattern (reggae / Ghana praise / gospel highlife),
  * the song's own kick and snare accents added on conga and slap,
  * the song's swing (straight 16ths vs triplet feel),
  * natural variation (velocity layers, round-robin samples, tiny timing drift).

Samples: Versilian Community Sample Library, CC0 (see samples/LICENSE.txt).
"""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 44100
import os
KIT = Path(os.environ.get("STEMLOOP_KIT", Path(__file__).parent / "samples"))
STEPS = 16  # per 4/4 bar

# Pattern lanes: 2 bars x 16 sixteenths. X = accent, x = normal, o = soft, . = rest.
# (instrument, pan -1..1, gain) -> pattern
STYLES = {
    "reggae": {
        "label": "Reggae",
        "lanes": [
            ("shaker", 0.35, 0.46, "ooXx" * 4 + "ooXx" * 4),
            ("wood", -0.25, 0.55, "........X......." + "........X.....x."),
            ("conga_mute", -0.15, 0.50, "..x...x...x...x." + "..x...x...x...x."),
            ("tumba_open", 0.0, 0.80, "........X......." + "........X......o"),
            ("quinto_open", 0.30, 0.45, ".......o.......x" + "...o...x.....xX."),
            ("cowbell_mute", -0.45, 0.34, "..o...o...o...o." + "..o...o...o...o."),
        ],
        "accent_low": "tumba_mute", "accent_high": "quinto_slap",
    },
    "praise": {
        "label": "Ghana Praise",
        "lanes": [
            ("agogo_hi", -0.40, 0.52, "X..x..x...x.x..." + "X..x..x...x.x..."),
            ("agogo_lo", -0.40, 0.38, "......X........." + "......X.......x."),
            ("shaker", 0.40, 0.30, "Xoxo" * 4 + "Xoxo" * 4),
            ("clap", 0.10, 0.48, "....X.......X..." + "....X.......X..."),
            ("conga_mute", -0.10, 0.40, "o.o.....o.o....." + "o.o.....o.o....."),
            ("quinto_slap", 0.25, 0.55, "....X..........." + "....X.......x..."),
            ("quinto_open", -0.10, 0.60, "............X.X." + "............X.X."),
            ("tumba_open", 0.05, 0.50, "..............Xx" + "...............X"),
            ("tamb", 0.55, 0.20, "..x...x...x...x." + "..x...x...x...x."),
        ],
        "accent_low": "tumba_open", "accent_high": "clap",
    },
    "highlife": {
        "label": "Gospel Highlife",
        "lanes": [
            ("agogo_hi", -0.40, 0.58, "x.X..x.x.X..x.x." + "x.X..x.x.X.x..x."),
            ("agogo_lo", -0.40, 0.46, "X.......X......." + "X.......X......."),
            ("clave", 0.30, 0.42, "X..X..X........." + "....X...X......."),
            ("shaker", 0.40, 0.42, "Xoxo" * 4 + "Xoxo" * 4),
            ("conga_mute", -0.10, 0.36, "o.o.o.o.o.o.o.o." + "o.o.o.o.o.o.o.o."),
            ("quinto_open", -0.10, 0.58, "......X.......X." + "......X.......X."),
            ("tumba_open", 0.05, 0.48, "X.......X..x...." + "X.......X..x...."),
            ("quinto_slap", 0.25, 0.48, "....X.......X..." + "....X.......X..x"),
            ("cabasa", 0.55, 0.30, "..x...x...x...x." + "..x...x...x...x."),
        ],
        "accent_low": "tumba_open", "accent_high": "quinto_slap",
    },
}
VEL = {"X": 1.0, "x": 0.72, "o": 0.45}


# Hand drums are tuned up (semitones) and low-cut (Hz) so they sound like the tight,
# bright African hand drums on stage loops rather than deep Latin congas.
TUNE = {"tumba": 8, "conga": 9, "quinto": 5, "bongo": 3}
LOW_CUT = {"tumba": 280, "conga": 300, "quinto": 330, "bongo": 350}


@lru_cache(maxsize=1)
def _kit():
    from scipy.signal import butter, sosfilt
    index = json.loads((KIT / "index.json").read_text())
    kit = {}
    for name, items in index.items():
        cut = next((f for k, f in LOW_CUT.items() if name.startswith(k)), 250)
        sos = butter(2, cut, "highpass", fs=SR, output="sos")
        layers = []
        for it in items:
            y, sr = sf.read(str(KIT / it["file"]), dtype="float32", always_2d=True)
            y = y.T
            semi = next((v for k, v in TUNE.items() if name.startswith(k)), 0)
            if semi:
                from scipy.signal import resample_poly
                from fractions import Fraction
                fr = Fraction(2 ** (-semi / 12)).limit_denominator(200)
                y = resample_poly(y, fr.numerator, fr.denominator, axis=1)
            y = sosfilt(sos, y, axis=1).astype(np.float32)
            y /= np.abs(y).max() + 1e-9
            layers.append((it["vel"], y))
        kit[name] = layers
    # the shaker alternates down / up strokes like a real player
    kit["shaker"] = kit["shaker_down"] + kit["shaker_up"]
    return kit


def _pick(kit, inst, vel, rng, stroke=0):
    layers = kit[inst]
    if inst == "shaker":
        half = len(kit["shaker_down"])
        layers = layers[:half] if stroke % 2 == 0 else layers[half:]
    vmax = max(v for v, _ in layers)
    want = 1 + vel * (vmax - 1)
    best = min(abs(v - want) for v, _ in layers)
    choices = [a for v, a in layers if abs(v - want) == best]
    return choices[rng.integers(len(choices))]


def _step_offsets(swing):
    """Position of each 16th inside a beat (in beats). swing 0 = straight, 1 = full triplet feel."""
    straight = np.array([0, 0.25, 0.5, 0.75])
    triplet = np.array([0, 1 / 3, 2 / 3, 5 / 6])
    return straight * (1 - swing) + triplet * swing


def _schedule(style, bars, swing, accents, rng):
    """List of (time_in_bar_fraction, bar_index, instrument, velocity, pan, gain)."""
    spec = STYLES[style]
    offs = _step_offsets(swing)
    hits = []
    for b in range(bars):
        for inst, pan, gain, pat in spec["lanes"]:
            for s in range(STEPS):
                ch = pat[(b % 2) * STEPS + s]
                if ch in VEL:
                    hits.append(((s // 4 + offs[s % 4]) / 4, b, inst, VEL[ch], pan, gain, s))
        # the song's own kick / snare accents (skipped where the style already plays that drum)
        if accents:
            taken = {(h[2], h[6]) for h in hits if h[1] == b}
            for key, inst, vel, pan, gain in (("kick", spec["accent_low"], 0.8, 0.0, 0.55),
                                              ("snare", spec["accent_high"], 0.75, 0.15, 0.45)):
                for s in accents.get(key, []):
                    if (inst, s) not in taken:
                        hits.append(((s // 4 + offs[s % 4]) / 4, b, inst, vel, pan, gain, s))
    return hits


def render_bars(style, bar_starts, bar_lengths, total_len, swing=0.0, accents=None, seed=0, wrap=False):
    """Render the style over the given bars (seconds). wrap=True folds tails into the start (seamless loop)."""
    kit = _kit()
    rng = np.random.default_rng(seed)
    tail = int(1.7 * SR)
    out = np.zeros((2, total_len + tail), np.float32)
    hits = _schedule(style, len(bar_starts), swing, accents, rng)
    stroke = 0
    for frac, b, inst, vel, pan, gain, step in hits:
        v = float(np.clip(vel * rng.normal(1.0, 0.07), 0.2, 1.0))
        t = bar_starts[b] + frac * bar_lengths[b] + rng.normal(0, 0.003)  # ~3 ms human drift
        if inst == "shaker":
            stroke += 1
        smp = _pick(kit, inst, v, rng, stroke)
        s0 = max(0, int(round(t * SR)))
        if s0 >= total_len:
            continue
        g = gain * v ** 1.4
        l, r = g * np.sqrt((1 - pan) / 2) * 1.414, g * np.sqrt((1 + pan) / 2) * 1.414
        mono = smp.mean(0) if smp.shape[0] == 2 else smp[0]
        n = min(len(mono), out.shape[1] - s0)
        out[0, s0:s0 + n] += l * mono[:n]
        out[1, s0:s0 + n] += r * mono[:n]
    if wrap:
        out[:, :tail] += out[:, total_len:total_len + tail]
    out = out[:, :total_len]
    peak = float(np.abs(out).max())
    if peak > 0:
        out *= 0.89 / peak  # about -1 dB
    return out


def loop(style, bpm, bars=2, swing=0.0, accents=None, seed=0):
    """A seamless loop exactly `bars` bars long at `bpm`."""
    bar = 4 * 60.0 / bpm
    n = int(round(bars * bar * SR))
    starts = [i * bar for i in range(bars)]
    return render_bars(style, starts, [bar] * bars, n, swing, accents, seed, wrap=True)


def full_song(style, downbeats, duration, bpm, swing=0.0, accents=None, seed=0):
    """Percussion for the whole song, following the song's own bar lines (also for live bands)."""
    db = list(np.asarray(downbeats, float))
    bar = 4 * 60.0 / bpm
    while db and db[-1] + bar < duration:  # extend to the end of the song
        db.append(db[-1] + bar)
    starts = [d for d in db if d < duration]
    lens = [(starts[i + 1] - starts[i]) if i + 1 < len(starts) else bar for i in range(len(starts))]
    out = render_bars(style, starts, lens, int(duration * SR), swing, accents, seed)
    fade = int(3 * SR)
    out[:, -fade:] *= np.linspace(1, 0, fade)
    return out


# ---------------------------------------------------------------- song analysis helpers

def song_accents(drums_mono, sr, bar_start, bar_len, n_bars):
    """Kick / snare positions (16th steps) in the song's main groove."""
    import librosa
    S = np.abs(librosa.stft(drums_mono, n_fft=2048, hop_length=256))
    fr = librosa.fft_frequencies(sr=sr, n_fft=2048)
    res = {}
    for name, lo, hi in (("kick", 30, 150), ("snare", 150, 2500)):
        env = librosa.onset.onset_strength(S=librosa.amplitude_to_db(S[(fr >= lo) & (fr < hi)], ref=np.max),
                                           sr=sr, hop_length=256)
        vals = np.zeros(STEPS)
        for b in range(n_bars):
            pos = bar_start + b * bar_len + bar_len * np.arange(STEPS) / STEPS
            idx = np.clip((pos * sr / 256).astype(int), 0, len(env) - 1)
            vals += np.maximum.reduce([env[np.clip(idx + d, 0, len(env) - 1)] for d in (-2, -1, 0, 1, 2)])
        vals /= max(n_bars, 1)
        thr = vals.mean() + 1.0 * vals.std()
        res[name] = [int(s) for s in np.where(vals > thr)[0]][:5]
    return res


def song_swing(drums_mono, sr, downbeats, bar_len):
    """0 = straight 16ths, 1 = triplet (12/8) feel, measured from the song's drums."""
    import librosa
    on = librosa.onset.onset_detect(y=drums_mono, sr=sr, units="time", hop_length=256)
    if len(on) < 20 or len(downbeats) < 2:
        return 0.0
    beat = bar_len / 4
    pos = ((on - downbeats[0]) / beat) % 1.0
    straight = np.sum(np.minimum(np.abs(pos - 0.25), np.abs(pos - 0.75)) < 0.04)
    trip = np.sum(np.minimum(np.abs(pos - 1 / 3), np.abs(pos - 2 / 3)) < 0.04)
    if straight + trip < 10:
        return 0.0
    return float(np.clip(trip / (straight + trip), 0, 1)) * 0.8  # never fully rigid triplets


def recommend_styles(bpm, accents):
    """Order the styles by how well they fit the song."""
    kick = set((accents or {}).get("kick", []))
    one_drop = 8 in kick and 0 not in kick
    if one_drop or bpm < 85:
        order = ["reggae", "highlife", "praise"]
    elif bpm >= 118:
        order = ["praise", "highlife", "reggae"]
    else:
        order = ["highlife", "praise", "reggae"]
    return order


NAMES = {"agogo_hi": "Bell", "agogo_lo": "Low bell", "cowbell_mute": "Cowbell", "shaker": "Shaker", "clap": "Claps",
         "clave": "Claves", "wood": "Woodblock", "cabasa": "Cabasa", "tamb": "Tambourine", "conga_mute": "Conga",
         "conga_open": "Conga", "quinto_open": "High drum", "quinto_slap": "Slap", "tumba_open": "Low drum",
         "tumba_mute": "Low drum"}
FAMILY = {"agogo": "bell", "cowbell": "bell", "clave": "wood", "wood": "wood", "shaker": "shaker", "cabasa": "shaker",
          "tamb": "shaker", "clap": "clap", "conga": "drum", "quinto": "drum", "tumba": "drum", "bongo": "drum"}


def pattern_rows(style, accents=None):
    """The 2-bar pattern for display: one row per instrument, 32 steps of 0..3 (rest..accent)."""
    lvl = {".": 0, "o": 1, "x": 2, "X": 3}
    rows = []
    for inst, _, _, pat in STYLES[style]["lanes"]:
        rows.append({"name": NAMES.get(inst, inst), "family": next(v for k, v in FAMILY.items() if inst.startswith(k)),
                     "steps": [lvl[c] for c in pat]})
    if accents and (accents.get("kick") or accents.get("snare")):
        steps = [0] * 32
        for b in (0, 16):
            for s in accents.get("kick", []):
                steps[b + s] = 3
            for s in accents.get("snare", []):
                steps[b + s] = max(steps[b + s], 2)
        rows.append({"name": "From the song", "family": "song", "steps": steps})
    return rows
