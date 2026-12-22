"""Pieces of a long song, separated apart and joined, must equal the song done in one go."""
import sys
sys.path.insert(0, ".")
import numpy as np
from pipeline.chunked import plan_chunks, stitch

SR = 44100


def test_plan_covers_the_song_with_overlaps():
    n = int(7 * 60 * SR)
    ch = plan_chunks(n, SR)
    assert ch[0][0] == 0 and ch[-1][1] == n and len(ch) >= 6
    for (a1, b1), (a2, b2) in zip(ch, ch[1:]):
        assert a2 < b1 and (b1 - a2) / SR >= 5.9            # every seam has a full overlap
        assert (b1 - a1) / SR < 80
    assert plan_chunks(int(90 * SR), SR) == [(0, int(90 * SR))]  # short songs: one piece


def test_stitch_is_seamless():
    rng = np.random.default_rng(0)
    n = int(5 * 60 * SR)
    song = rng.standard_normal((2, n)).astype(np.float32) * 0.1
    # a "separator" that splits a sound into fixed shares, the way a real one would (same for every piece)
    fake = lambda x: {"vocals": x * 0.5, "drums": x * 0.3, "other": x * 0.2}
    pieces = [(a, b, fake(song[:, a:b])) for a, b in plan_chunks(n, SR)]
    out = stitch(pieces, n, SR)
    whole = fake(song)
    for k in whole:
        assert np.max(np.abs(out[k] - whole[k])) < 1e-5, k
    # the parts still add up to the song
    assert np.max(np.abs(sum(out.values()) - song)) < 1e-5


def test_guitar_and_piano_decided_for_the_whole_song():
    from pipeline.separate import merge_small_parts
    n = SR * 10
    other = np.ones((2, n), np.float32) * 0.2
    stems = {"other": other.copy(), "guitar": np.ones((2, n), np.float32) * 0.3, "piano": np.ones((2, n), np.float32) * 0.01}
    out = merge_small_parts(stems)
    assert "guitar" in out and "piano" not in out
    assert np.allclose(out["other"], 0.21)                   # the quiet piano went back into "other"
