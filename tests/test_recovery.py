"""When things go wrong: a machine that dies mid-song, and the same song sent twice."""
import subprocess
import sys
import time

sys.path.insert(0, ".")
import pytest
from fastapi.testclient import TestClient

from backend.accounts import Accounts
from backend.webapp import create_app, run_job


def _song(tmp_path, f):
    p = tmp_path / f"s{f}.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=f={f}:d=60", "-ac", "1", "-ar", "8000",
                    "-b:a", "8k", str(p)], check=True)
    return (f"song{f}.mp3", p.read_bytes(), "audio/mpeg")


@pytest.fixture
def setup(tmp_path):
    store, acc = {}, Accounts({})
    c = TestClient(create_app(tmp_path, store, spawn=lambda j: None, accounts=acc))
    tok = c.post("/api/auth/signup", json={"name": "A", "email": "a@example.com", "password": "longpassword"}).json()["token"]
    return c, store, acc, {"authorization": f"Bearer {tok}"}


def _songs_left(c, H):
    me = c.get("/api/me", headers=H).json()
    u = me["me"]
    return (u["welcome"], u["free_songs_left"])


def test_a_dead_machine_gives_the_song_back_once(tmp_path, setup):
    c, store, acc, H = setup
    before = _songs_left(c, H)
    jid = c.post("/api/jobs", files={"file": _song(tmp_path, 220)}, headers=H).json()["jobId"]
    assert _songs_left(c, H) != before                         # the song was counted
    store[jid] = {**store[jid], "status": "processing", "updated": time.time() - 21 * 60}   # silent for 21 min
    r = c.get(f"/api/jobs/{jid}").json()
    assert r["status"] == "error" and "wasn't counted" in r["error"]
    assert _songs_left(c, H) == before                         # given back
    c.get(f"/api/jobs/{jid}")                                  # asking again gives nothing more
    assert _songs_left(c, H) == before
    # a late failure report from that machine must not refund a second time
    (tmp_path / "jobs" / jid).mkdir(parents=True, exist_ok=True)
    refunds = []
    run_job(tmp_path, store, jid, lambda *a: (_ for _ in ()).throw(RuntimeError("boom")), on_fail=refunds.append)
    assert refunds == []


def test_the_same_song_twice_is_one_job_and_one_charge(tmp_path, setup):
    c, store, acc, H = setup
    song = _song(tmp_path, 330)
    first = c.post("/api/jobs", files={"file": song}, headers=H).json()
    after_first = _songs_left(c, H)
    again = c.post("/api/jobs", files={"file": song}, headers=H).json()      # a double tap, or a retry
    assert again["jobId"] == first["jobId"] and again.get("reused")
    assert _songs_left(c, H) == after_first                                     # not charged again
    other = c.post("/api/jobs", files={"file": _song(tmp_path, 440)}, headers=H).json()
    assert other["jobId"] != first["jobId"]
    # a song whose job failed can be sent again and is processed afresh
    store[first["jobId"]] = {**store[first["jobId"]], "status": "error"}
    retry = c.post("/api/jobs", files={"file": song}, headers=H).json()
    assert retry["jobId"] != first["jobId"]
