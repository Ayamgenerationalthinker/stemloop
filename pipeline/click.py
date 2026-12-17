"""Click track generation (accented downbeats, count-in)."""
import numpy as np


def _tick(sr, freq, length=0.035, gain=0.8):
    t = np.arange(int(length * sr)) / sr
    env = np.exp(-t * 90)
    return (gain * env * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def render_click(times, accents, n_samples, sr):
    """Place ticks at `times` (seconds). accents[i] True = bar start (higher pitch)."""
    hi, lo = _tick(sr, 2000, gain=0.9), _tick(sr, 1200, gain=0.6)
    out = np.zeros(n_samples, np.float32)
    for t, acc in zip(times, accents):
        s = int(round(t * sr))
        if s < 0 or s >= n_samples:
            continue
        tk = hi if acc else lo
        e = min(n_samples, s + len(tk))
        out[s:e] += tk[: e - s]
    return np.stack([out, out])


def song_click(beats, downbeats, bpm, beats_per_bar, steady, duration, sr):
    """Click that lines up with the original song from start to end."""
    if steady:
        period = 60.0 / bpm
        first_db = downbeats[0]
        k0 = int(np.floor(first_db / period))
        times = first_db - k0 * period + period * np.arange(int(duration / period) + 2)
        bar_idx = np.round((times - first_db) / period).astype(int)
        accents = bar_idx % beats_per_bar == 0
    else:  # live band: follow the drummer's real timing
        times = np.asarray(beats)
        accents = np.array([np.min(np.abs(downbeats - t)) < 0.05 for t in times])
    return render_click(times, accents, int(duration * sr), sr)


def loop_click(bars, beats_per_bar, bpm, sr):
    """A click exactly one loop long (loops together with the drum loop)."""
    period = 60.0 / bpm
    n_beats = bars * beats_per_bar
    times = period * np.arange(n_beats)
    accents = np.arange(n_beats) % beats_per_bar == 0
    return render_click(times, accents, int(round(n_beats * period * sr)), sr)


def play_along(loop, bars, beats_per_bar, bpm, sr, repeats=8, count_in_bars=1, click_gain=0.6):
    """Count-in bar of clicks, then the loop repeated with click on top (practice track)."""
    period = 60.0 / bpm
    ci = count_in_bars * beats_per_bar
    count_in = render_click(period * np.arange(ci), np.arange(ci) % beats_per_bar == 0,
                            int(round(ci * period * sr)), sr)
    body = np.tile(loop, (1, repeats))
    clk = np.tile(loop_click(bars, beats_per_bar, bpm, sr), (1, repeats))
    n = min(body.shape[1], clk.shape[1])
    body = body[:, :n] + click_gain * clk[:, :n]
    return np.concatenate([count_in, body], axis=1)
