"""Click track generation (accented downbeats, count-in)."""
import numpy as np

CLICK_VERSION = 4      # 2: beats locked to the drummer; 3-4: Moises's click sound (keep backend/webapp.py in step)


def _tick(sr, freq=1240.0, gain=0.8):
    """The click practice apps like Moises use, matched to a recording of Moises's metronome: a
    short, smooth, almost pure tone at about 1240 Hz (a faint third harmonic 22 dB down), rising
    over ~5 ms and gone ~10 ms after its peak. The same click on every beat."""
    rise, fall = 0.0029, 0.0039                      # Gaussian widths (s) before and after the peak
    t0 = 3.2 * rise
    t = np.arange(int((t0 + 4 * fall) * sr)) / sr
    env = np.where(t < t0, np.exp(-0.5 * ((t - t0) / rise) ** 2), np.exp(-0.5 * ((t - t0) / fall) ** 2))
    ph = 2 * np.pi * freq * (t - t0)
    x = (np.sin(ph) + 0.08 * np.sin(3 * ph)) * env
    return (gain * x / np.abs(x).max()).astype(np.float32)


TICK_LEAD = 3.2 * 0.0029           # the tick's peak comes this long after it starts: start it early


def render_click(times, accents, n_samples, sr):
    """Place ticks at `times` (seconds), each tick's peak on its beat. accents[i] True = bar start."""
    hi = lo = _tick(sr)                  # like Moises: the same click on every beat
    out = np.zeros(n_samples, np.float32)
    for t, acc in zip(times, accents):
        s = int(round((t - TICK_LEAD) * sr))
        tk = hi if acc else lo
        if s >= n_samples or s + len(tk) <= 0:
            continue
        a = max(0, -s)
        e = min(n_samples, s + len(tk))
        out[s + a:e] += tk[a: e - s]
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
