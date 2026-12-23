"""Live loops: cut on the real beat, exact length, joins that don't click, honest labels, the right
files in the right folders, and only for the song's owner on a paid plan."""
import json
import subprocess
import sys
import time
import zipfile

sys.path.insert(0, ".")
import numpy as np
import pytest
import soundfile as sf

from pipeline import liveloops as L
from tests.synth import kick, snare, hat

SR = 44100


def groove(meter, bpm, bars, change_at=None, seed=0):
    """A band with a known groove: drums plus bass and chords repeating every 2 bars. In 6/8
    (meter 2) a bar is two dotted-quarter beats of three eighths each. From `change_at` (a bar
    number) the groove and chords change. Returns drums, instrumental, true downbeats, beats."""
    beat = 60.0 / bpm
    sub = 3 if meter == 2 else 2                      # eighths per beat
    bar_len = beat * meter
    n = int((bars * bar_len + 2) * SR)
    drums = np.zeros(n)
    music = np.zeros(n)
    k, s, h = kick(), snare(), hat()
    downbeats, beats = [], []
    t0 = 0.5
    for b in range(bars):
        tb = t0 + b * bar_len
        downbeats.append(tb)
        changed = change_at is not None and b >= change_at
        for j in range(meter):
            beats.append(tb + j * beat)
        for e in range(meter * sub):
            t = tb + e * beat / sub
            i = int(t * SR)
            drums[i:i + len(h)] += h[: n - i]
            if e == 0 or (changed and e % sub == 0):
                drums[i:i + len(k)] += k[: n - i]
            if (not changed and e == sub * (meter - 1)) or (changed and e == 1):
                drums[i:i + len(s)] += s[: n - i]
        root = [110.0, 146.8][b % 2] if not changed else [98.0, 130.8][b % 2]
        tt = np.arange(int(bar_len * SR)) / SR
        i = int(tb * SR)
        tone = 0.2 * np.sin(2 * np.pi * root * tt) + 0.1 * np.sin(2 * np.pi * root * 2.52 * tt)
        music[i:i + len(tt)] += tone[: n - i]
    drums = np.stack([drums, drums]).astype(np.float32) * 0.3
    inst = (drums + np.stack([music, music]).astype(np.float32)).astype(np.float32)
    return drums, inst, np.array(downbeats), np.array(beats), bar_len


def make_song(tmp_path, meter=4, bpm=120.0, bars=24, change_at=None, wobble=0.04, seed=0):
    drums, inst, db, bt, bar_len = groove(meter, bpm, bars, change_at, seed)
    out = tmp_path / "out"
    (out / "stems").mkdir(parents=True, exist_ok=True)
    sf.write(out / "stems" / "drums.flac", drums.T, SR, subtype="PCM_24")
    sf.write(out / "stems" / "instrumental.flac", inst.T, SR, subtype="PCM_24")
    r = np.random.default_rng(seed)
    shift = r.uniform(-wobble, wobble, len(db))            # a beat tracker's bars are never exact
    noisy = db + shift
    bt = bt.copy()
    for d0, sh in zip(db, shift):                            # ...and its beats wobble with them
        bt[np.isclose(bt, d0)] += sh
    report = {"downbeats": noisy.round(3).tolist(), "beats": bt.round(3).tolist(), "bpm": bpm,
              "meter": meter, "duration_seconds": inst.shape[1] / SR, "steady_tempo": True, "title": "Test song"}
    files = {"stem_drums": "stems/drums.flac", "stem_instrumental": "stems/instrumental.flac"}
    return out, files, report, db, bar_len, inst, drums


@pytest.mark.parametrize("meter,bpm,ts", [(4, 120.0, "4/4"), (3, 96.0, "3/4"), (2, 66.0, "6/8")])
def test_loops_land_on_the_beat_with_exact_length(tmp_path, meter, bpm, ts):
    out, files, report, true_db, bar_len, inst, drums = make_song(tmp_path, meter, bpm)
    req = {"sections": [{"name": "Verse", "start": true_db[4], "end": true_db[12], "length": "whole"},
                        {"name": "Chorus", "start": true_db[8], "end": true_db[20], "length": 4}],
           "modes": ["backing", "drums"], "rate": 44100, "bits": 24}
    meta = L.make_live_loops(out, files, report, req, tmp_path / "loops")
    for e in meta["loops"]:
        assert abs(e["start"] - min(true_db, key=lambda t: abs(t - e["start"]))) < 0.006, e   # on a real bar line
        assert e["bars"] == (8 if e["name"] == "Verse" else 4)
        beats_per_bar = 2 if meter == 2 else meter
        assert abs(e["bpm"] - (bpm if meter != 2 else bpm)) / bpm < 0.004, e["bpm"]
        assert e["steady"] and e["time_signature"] == ts
        for m in ("backing", "drums"):
            y, sr = sf.read(tmp_path / "loops" / e["files"][m], dtype="float32", always_2d=True)
            assert sr == 44100
            want = e["bars"] * bar_len
            assert abs(len(y) / sr - want) < 0.003, (len(y) / sr, want)          # a whole number of bars
        assert e["repeat"]["label"] == "seamless", e["repeat"]


def test_the_loop_point_continues_the_song(tmp_path):
    """The loop's last sample is the one the song plays just before the loop's first: no click."""
    out, files, report, true_db, bar_len, inst, drums = make_song(tmp_path)
    req = {"sections": [{"name": "A", "start": true_db[4], "end": true_db[8]}], "modes": ["backing"], "rate": 44100, "bits": 24}
    meta = L.make_live_loops(out, files, report, req, tmp_path / "loops")
    e = meta["loops"][0]
    y, _ = sf.read(tmp_path / "loops" / e["files"]["backing"], dtype="float32", always_2d=True)
    a = e["start_sample"]
    assert np.allclose(y[-1], inst[:, a - 1], atol=2e-4)                    # the song's own previous sample
    assert np.allclose(y[0], inst[:, a], atol=2e-4)
    # the body of the loop is the recording, untouched
    assert np.allclose(y[100:-int(0.011 * SR)].T, inst[:, a + 100:a + len(y) - int(0.011 * SR)], atol=2e-4)


def test_music_that_changes_is_not_called_a_loop(tmp_path):
    out, files, report, true_db, *_ = make_song(tmp_path, change_at=12)
    req = {"sections": [{"name": "Before the change", "start": true_db[4], "end": true_db[12]}],
           "modes": ["drums"], "rate": 44100, "bits": 24}
    e = L.make_live_loops(out, files, report, req, tmp_path / "loops")["loops"][0]
    assert e["repeat"]["label"] == "changes", e["repeat"]


def test_modes_formats_and_pack(tmp_path):
    out, files, report, true_db, bar_len, inst, drums = make_song(tmp_path)
    req = {"sections": [{"name": "Intro", "start": true_db[0], "end": true_db[4]},
                        {"name": "Verse", "start": true_db[4], "end": true_db[12]}],
           "modes": ["backing", "drums"], "rate": 48000, "bits": 16, "drums_in_backing": False}
    meta = L.make_live_loops(out, files, report, req, tmp_path / "loops")
    e = meta["loops"][1]
    info = sf.info(tmp_path / "loops" / e["files"]["backing"])
    assert info.samplerate == 48000 and info.subtype == "PCM_16"
    assert abs(info.duration - e["bars"] * bar_len) < 0.003
    # without the drums, the backing is the band alone
    b, _ = sf.read(tmp_path / "loops" / e["files"]["backing"], dtype="float32", always_2d=True)
    d, _ = sf.read(tmp_path / "loops" / e["files"]["drums"], dtype="float32", always_2d=True)
    assert np.sqrt((d ** 2).mean()) > 0.01 and np.corrcoef(b[:, 0], d[:, 0])[0, 1] < 0.2
    with zipfile.ZipFile(tmp_path / "loops" / meta["zip"]) as z:
        names = z.namelist()
    root = "Test song Live Loops/"
    assert any(n.startswith(root + "Full_Backings/02 Verse - 120") for n in names)
    assert any(n.startswith(root + "Drum_Percussion/02 Verse Drums - 120") for n in names)
    assert root + "Metadata/tempo.txt" in names and root + "Metadata/section_information.json" in names
    assert root + "Using these loops in Ableton Live.txt" in names
    info = json.loads((tmp_path / "loops" / root / "Metadata" / "section_information.json").read_text())
    assert info["sample_rate"] == 48000 and info["bit_depth"] == 16 and len(info["loops"]) == 2


def test_tempo_that_moves_is_not_called_steady(tmp_path):
    """A band that speeds up: the loop's BPM is its average and it is not marked steady."""
    beat0, n_bars = 0.5, 16
    t, times = 0.5, []
    for b in range(n_bars * 4 + 1):
        times.append(t)
        t += 60 / (100 + 30 * b / (n_bars * 4))           # 100 -> 130 BPM
    n = int((t + 2) * SR)
    d = np.zeros(n)
    k = kick()
    for tt in times:
        i = int(tt * SR)
        d[i:i + len(k)] += k[: n - i]
    drums = np.stack([d, d]).astype(np.float32) * 0.3
    out = tmp_path / "out"
    (out / "stems").mkdir(parents=True)
    sf.write(out / "stems" / "drums.flac", drums.T, SR)
    sf.write(out / "stems" / "instrumental.flac", drums.T, SR)
    db = times[::4]
    report = {"downbeats": db, "beats": times, "bpm": 115, "meter": 4, "duration_seconds": n / SR, "title": "Live"}
    files = {"stem_drums": "stems/drums.flac", "stem_instrumental": "stems/instrumental.flac"}
    e = L.make_live_loops(out, files, report, {"sections": [{"name": "All", "start": db[0], "end": db[12]}],
                                                "modes": ["drums"]}, tmp_path / "loops")["loops"][0]
    assert not e["steady"]
    assert "about" in e["files"]["drums"]                    # named as an average, not a fixed tempo


# ------------------------------------------------------------------ server: who may make and download them
from fastapi.testclient import TestClient

from backend.accounts import Accounts
from backend.webapp import create_app, run_render


@pytest.fixture
def server(tmp_path):
    store, acc = {}, Accounts({})
    calls = []

    def spawn_render(kind, job_id, params):
        calls.append(kind)
        run_render(tmp_path, store, kind, job_id, params)

    c = TestClient(create_app(tmp_path, store, spawn=lambda j: None, accounts=acc, spawn_render=spawn_render))
    toks = [c.post("/api/auth/signup", json={"name": n, "email": f"{n}@example.com", "password": "longpassword"}).json()["token"]
            for n in ("owner", "other")]
    jid = "1111111122224333844455555555aaaa"
    jd = tmp_path / "jobs" / jid
    out, files, report, true_db, *_ = make_song(jd)
    owner = acc.user_for(toks[0])
    store[jid] = {"status": "done", "tier": "full", "uid": owner["id"], "filename": "My Song.mp3",
                  "report": {**report, "files": files, "tier": "full"}}
    body = {"sections": [{"name": "Verse", "start": true_db[4], "end": true_db[12]}], "modes": ["backing", "drums"]}
    return c, store, acc, toks, jid, body, calls


def test_free_plan_and_other_people_cannot_make_loops(server):
    c, store, acc, toks, jid, body, calls = server
    H0, H1 = ({"authorization": f"Bearer {t}"} for t in toks)
    r = c.post(f"/api/jobs/{jid}/liveloops", json=body, headers=H0)
    assert r.status_code == 402 and "Unlimited" in r.json()["detail"]       # owner, but on the free plan
    for t in toks:
        u = acc.user_for(t)
        u["pass_until"] = time.time() + 86400
        acc._save(u)
    assert c.post(f"/api/jobs/{jid}/liveloops", json=body, headers=H1).status_code == 404   # not their song
    assert c.post(f"/api/jobs/{jid}/liveloops", json=body).status_code == 401              # not signed in
    assert calls == []


def test_owner_on_a_paid_plan_gets_signed_links_that_expire(server):
    c, store, acc, toks, jid, body, calls = server
    u = acc.user_for(toks[0])
    u["pass_until"] = time.time() + 86400
    acc._save(u)
    H = {"authorization": f"Bearer {toks[0]}"}
    r = c.post(f"/api/jobs/{jid}/liveloops", json=body, headers=H).json()
    assert r["status"] == "done" and calls == ["liveloops"]
    loop = r["meta"]["loops"][0]
    assert loop["bars"] == 8 and loop["repeat"]["label"] == "seamless"
    got = c.get(loop["urls"]["backing"])
    assert got.status_code == 200 and got.content[:4] == b"RIFF"
    assert c.get(r["zip_url"]).content[:2] == b"PK"
    bad = loop["urls"]["drums"].replace("sig=", "sig=0")
    assert c.get(bad).status_code == 403                                   # tampered link
    old = loop["urls"]["drums"].split("?")[0] + "?exp=1&sig=" + loop["urls"]["drums"].split("sig=")[1]
    assert c.get(old).status_code == 403                                   # expired link
    again = c.post(f"/api/jobs/{jid}/liveloops", json=body, headers=H).json()
    assert again["id"] == r["id"] and calls == ["liveloops"]               # same request: no second job
    assert c.get(f"/api/jobs/{jid}/liveloops/{r['id']}", headers={"authorization": f"Bearer {toks[1]}"}).status_code in (402, 404)
    bad_req = {**body, "sections": [{"name": "X", "start": 10, "end": 5000}]}
    assert c.post(f"/api/jobs/{jid}/liveloops", json=bad_req, headers=H).status_code == 400
