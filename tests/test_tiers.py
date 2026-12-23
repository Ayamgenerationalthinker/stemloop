"""Free plan vs Unlimited: what each song gets, enforced on the server."""
import subprocess
import sys
import time

sys.path.insert(0, ".")
import numpy as np
import pytest
from fastapi.testclient import TestClient

from tests.synth import variant

from backend.accounts import Accounts
from backend.webapp import create_app


@pytest.fixture
def song(tmp_path):
    p = tmp_path / "s.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=f=220:d=180", "-ac", "1", "-ar", "8000", "-b:a", "8k", str(p)], check=True)
    return ("song.mp3", p.read_bytes(), "audio/mpeg")


def test_first_song_full_then_free_songs_basic(tmp_path, song):
    store, acc = {}, Accounts({})
    c = TestClient(create_app(tmp_path, store, spawn=lambda j: None, accounts=acc))
    tok = c.post("/api/auth/signup", json={"name": "A", "email": "a@example.com", "password": "longpassword"}).json()["token"]
    H = {"authorization": f"Bearer {tok}"}
    first = c.post("/api/jobs", files={"file": song}, headers=H).json()["jobId"]
    second = c.post("/api/jobs", files={"file": variant(song, 1)}, headers=H).json()["jobId"]
    assert store[first]["tier"] == "full" and store[second]["tier"] == "basic"

    # pretend both finished
    for j, tier in ((first, "full"), (second, "basic")):
        store[j] = {**store[j], "status": "done", "report": {"tier": tier, "files": {"stem_vocals_mp3": "stems/vocals.mp3"}}}
    assert "all_zip" in c.get(f"/api/jobs/{first}").json()["urls"]
    assert "all_zip" not in c.get(f"/api/jobs/{second}").json()["urls"]
    for path, body in (("pitch", {"semitones": 2}), ("export", {"gains": {"vocals": 0, "drums": 1}})):
        r = c.post(f"/api/jobs/{second}/{path}", json=body, headers=H)
        assert r.status_code == 402 and "Unlimited" in r.json()["detail"], path
    assert c.get(f"/files/{second}/all.zip").status_code == 402
    assert c.post(f"/api/jobs/{second}/warm", headers=H).json()["status"] == "skipped"   # no free key work
    # adding from a link is Unlimited too
    r = c.post("/api/jobs/link", json={"url": "https://example.com/a.mp3"}, headers=H)
    assert r.status_code == 402

    # Unlimited: every song gets everything
    user = acc.user_for(tok)
    user["pass_until"] = time.time() + 86400
    acc._save(user)
    for j in (first, second):
        store[j] = {**store[j], "status": "done"}
    third = c.post("/api/jobs", files={"file": variant(song, 2)}, headers=H).json()["jobId"]
    assert store[third]["tier"] == "full"


def test_basic_songs_keep_only_vocals_and_the_rest(tmp_path):
    from pipeline.audio import SR
    from pipeline.process import process
    t = np.arange(SR * 30) / SR
    tone = lambda f: np.stack([np.sin(2 * np.pi * f * t)] * 2).astype(np.float32) * 0.2
    clicks = np.zeros((2, len(t)), np.float32)
    clicks[:, ::SR // 2] = 0.9
    stems = {"vocals": tone(440), "drums": clicks, "bass": tone(55), "other": tone(330)}
    mix = sum(stems.values())
    stems["instrumental"] = mix - stems["vocals"]
    stems["_basic"] = True
    import soundfile as sf
    src = tmp_path / "in.wav"
    sf.write(src, mix.T, SR)
    r = process(src, tmp_path / "out", stems=stems, quality="basic")
    names = {k for k in r["files"]}
    assert {"stem_vocals_play", "stem_instrumental_play"} <= names
    assert not any(k.startswith(("stem_drums", "stem_bass", "stem_other", "click")) for k in names)
    assert r["tier"] == "basic" and r["chords"] == [] and r["sections"] == []
    assert r["bpm"] > 0
