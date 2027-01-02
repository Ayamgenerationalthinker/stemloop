"""Free songs are a 2-minute preview; identical songs are reused; the monthly budget pauses new work."""
import sys, subprocess, time
sys.path.insert(0, ".")
import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from backend.accounts import Accounts
from backend import webapp as W


def long_song(path, seconds=150):
    t = np.arange(int(seconds * 22050)) / 22050
    y = 0.2 * np.sin(2 * np.pi * 220 * t) + 0.05 * np.random.default_rng(0).standard_normal(len(t))
    sf.write(path, np.stack([y, y]).T.astype(np.float32), 22050)


def length(path):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                                capture_output=True, text=True).stdout)


def client(tmp_path, store, spawned):
    def spawn(jid):
        src = next((tmp_path / "jobs" / jid).glob("input.*"))
        spawned.append((jid, length(src)))
    acc = Accounts({})
    return TestClient(W.create_app(tmp_path, store, spawn=spawn, accounts=acc)), acc


def sign(c, email):
    tok = c.post("/api/auth/signup", json={"name": "A", "email": email, "password": "longpassword"},
                 headers={"x-forwarded-for": f"9.9.{len(email)}.{ord(email[0])}, 1.2.3.4"}).json()["token"]
    return {"authorization": f"Bearer {tok}"}


def test_free_song_is_the_first_two_minutes_and_identical_songs_are_reused(tmp_path):
    store, spawned = {}, []
    c, acc = client(tmp_path, store, spawned)
    song = tmp_path / "Long.wav"
    long_song(song)
    a = sign(c, "ama@example.com")
    r = c.post("/api/jobs", files={"file": ("Long.wav", song.read_bytes(), "audio/wav")}, headers=a)
    jid = r.json()["jobId"]
    assert spawned and abs(spawned[0][1] - 120) < 1.0                 # only the first 2 minutes go to the GPU
    assert store[jid]["preview"]["seconds"] == 120 and store[jid]["preview"]["full_minutes"] > 2.4

    # the job finishes (as the worker would)
    out = tmp_path / "jobs" / jid / "out" / "stems"
    out.mkdir(parents=True)
    (out / "vocals.mp3").write_bytes(b"x" * 100)
    store[jid] = {**store[jid], "status": "done", "report": {"tier": "full", "files": {"stem_vocals_mp3": "stems/vocals.mp3"},
                                                            "duration_seconds": 120}}
    # someone else sends the exact same file: ready at once, nothing separated again
    b = sign(c, "kofi@example.com")
    n = len(spawned)
    r2 = c.post("/api/jobs", files={"file": ("Same.wav", song.read_bytes(), "audio/wav")}, headers=b).json()
    j2 = store[r2["jobId"]]
    assert len(spawned) == n and r2["jobId"] != jid
    assert j2["status"] == "done" and j2["uid"] != store[jid]["uid"] and j2["filename"] == "Same.wav"
    assert (tmp_path / "jobs" / r2["jobId"] / "out" / "stems" / "vocals.mp3").exists()
    got = c.get(f"/api/jobs/{r2['jobId']}", headers=b).json()
    assert got["status"] == "done"


def test_monthly_budget_pauses_free_songs_first(tmp_path):
    store, spawned = {}, []
    c, acc = client(tmp_path, store, spawned)
    song = tmp_path / "S.wav"
    long_song(song, 30)
    store[W._month_key("free")] = W.BUDGET_FREE
    store[W._month_key("all")] = W.BUDGET_FREE
    a = sign(c, "ama@example.com")
    r = c.post("/api/jobs", files={"file": ("S.wav", song.read_bytes(), "audio/wav")}, headers=a)
    assert r.status_code == 503 and "Free songs are full" in r.json()["detail"] and not spawned
    # an Unlimited member still gets songs until the overall budget is used
    b = sign(c, "kofi@example.com")
    u = acc.user_for(b["authorization"][7:])
    u = acc._fresh(u); u["pass_until"] = time.time() + 86400; acc._save(u)
    assert acc.has_paid(acc.user_for(b["authorization"][7:]))
    r = c.post("/api/jobs", files={"file": ("S.wav", song.read_bytes(), "audio/wav")}, headers=b)
    assert r.status_code == 200 and spawned
    store[W._month_key("all")] = W.BUDGET_ALL
    long_song(song, 31)
    r = c.post("/api/jobs", files={"file": ("S2.wav", song.read_bytes(), "audio/wav")}, headers=b)
    assert r.status_code == 503 and "paused" in r.json()["detail"]


def test_spend_is_counted(tmp_path):
    store = {}
    W.spend(store, 0.05, True)
    W.spend(store, 0.02, False)
    assert abs(store[W._month_key("all")] - 0.07) < 1e-9 and abs(store[W._month_key("free")] - 0.05) < 1e-9
    assert W.budget_left(store, True) is None


def test_paying_users_get_room_from_takings():
    import backend.webapp as W
    store = {W._month_key("all"): W.BUDGET_ALL + 1}
    assert W.budget_left(store, False) is not None                    # base budget used up
    assert W.budget_left(store, False, revenue_ghs=400) is None       # takings this month make room
    assert W.budget_left(store, True, revenue_ghs=400) is not None    # but not for free songs
