"""The click: the right tempo on busy gospel grooves, on the drummer's beat, following a live band."""
import sys
sys.path.insert(0, ".")
import numpy as np
import pytest

from pipeline import rhythm
from tests.synth import kick, snare, hat

SOUNDS = {"kick": kick, "snare": snare, "hat": hat}

SR = 44100


def groove(bpm=90.0, bars=40, drift=0.0, jitter_ms=4.0, seed=3):
    """A busy 4/4 praise groove: kick on every beat with 8th-note pushes, snare on 2 and 4 with
    16th ghost notes, 16th hats. Trackers tend to hear it at 120 or 135. Returns (drums, beats)."""
    r = np.random.default_rng(seed)
    beat = 60.0 / bpm
    total = int((bars * 4 * beat * (1 + abs(drift)) + 3) * SR)
    y = np.zeros(total)
    t, beats = 1.0, []
    for b in range(bars * 4):
        L = beat * (1 + drift * np.sin(2 * np.pi * b / 48))         # a live band breathes
        beats.append(t)
        hits = [(0, "kick"), (0, "hat")]
        hits += [(s, "hat") for s in (0.25, 0.5, 0.75)]
        if b % 2 == 1:
            hits += [(0, "snare")]
        hits += [(0.75, "snare")] if b % 4 == 2 else []              # ghost note
        hits += [(0.5, "kick")] if b % 4 in (1, 3) else []           # push
        for frac, name in hits:
            st = int((t + frac * L + r.normal(0, jitter_ms / 1000)) * SR)
            x = SOUNDS[name]()
            gain = 0.35 if (name == "snare" and frac) or (name == "hat" and frac) else 1.0
            y[st:st + len(x)] += gain * x[: total - st]
        t += L
    return y.astype(np.float32), np.array(beats)


def on_time(click, truth, tol=0.02):
    return np.mean([np.min(np.abs(click - x)) < tol for x in truth])


@pytest.mark.parametrize("bpm,drift", [(90, 0.0), (90, 0.03), (128, 0.02), (72, 0.0)])
def test_click_tempo_and_timing(bpm, drift):
    drums, truth = groove(bpm=bpm, drift=drift)
    rh = rhythm.analyze(None, drums, SR)
    assert abs(rh["bpm"] - bpm) / bpm < 0.02 + drift, rh["bpm"]
    assert on_time(rh["beats"], truth) > 0.9


def test_click_is_even():
    """The drummer is loose by a few ms; the click must not copy that."""
    drums, truth = groove(bpm=96, jitter_ms=10)
    b = rhythm.analyze(None, drums, SR)["beats"]
    b = b[(b > truth[0]) & (b < truth[-1])]
    assert np.std(np.diff(np.diff(b))) * 1000 < 6


def test_songs_made_before_get_a_new_click(tmp_path):
    """An older song (click from the old tracker) gets a click from its own drums, in time."""
    import soundfile as sf
    from backend import render
    drums, truth = groove(bpm=90)
    out = tmp_path / "out"
    (out / "stems").mkdir(parents=True)
    (out / "click").mkdir()
    sf.write(out / "stems" / "drums.flac", np.stack([drums, drums], 1), SR)
    sf.write(out / "click" / "click.flac", np.zeros((SR, 2)), SR)
    report = {"duration_seconds": len(drums) / SR, "bpm": 120.0,
              "files": {"stem_drums": "stems/drums.flac", "click_song": "click/click.flac",
                        "click_song_play": "click/click.m4a"}}
    new = render.remake_click(out, report)
    assert abs(new["bpm"] - 90) < 1 and new["click_v"] >= 2
    assert on_time(np.array(new["beats"]), truth) > 0.9
    for k in ("click_song", "click_song_mp3", "click_song_play"):
        assert (out / new["files"][k]).is_file()
    assert new["files"]["stem_drums"] == "stems/drums.flac"
