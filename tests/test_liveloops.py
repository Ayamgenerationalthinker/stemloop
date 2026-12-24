"""Live loops: the song's own beat for a section, as played, with no keyboard or voice leaking in;
cut on the real beat, exact length, joins that don't click, honest labels, the right files, and
only for the song's owner on a paid plan."""
import json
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
CHORDS = [(220, 277, 330), (196, 247, 294), (175, 220, 262), (247, 311, 370), (165, 208, 247)]


def bell():
    """A cowbell-like hit: two bright inharmonic partials, a sharp start, a short ring."""
    t = np.arange(int(0.12 * SR)) / SR
    return (0.5 * np.sin(2 * np.pi * 760 * t) + 0.35 * np.sin(2 * np.pi * 1140 * t)) * np.exp(-t * 30)


def groove(meter, bpm, bars, change_at=None, fills=False, seed=0, loose=False):
    """A song's beat as a church band plays it: a programmed percussion loop (a cowbell on every
    eighth, a shaker) running exactly the same in every bar, under a live drum kit (kick and snare,
    a few ms either way, with ghost notes and a fill every 4th bar), and a keyboard leaking into the
    drum part with a different chord each bar. In 6/8 (meter 2) a bar is two dotted quarters of three
    eighths. `change_at`: the kit's pattern changes from that bar. `fills`: no loop at all, only a
    drummer's scattered fills. `loose`: the bell plays a new random pattern every bar (nothing
    repeats). Returns drums, the loop alone, the percussion part (what the drum model leaves after
    taking out kick, toms and cymbals: the loop, the snare and the leak), instrumental, true bar
    lines, beats, bar length."""
    r = np.random.default_rng(seed)
    beat = 60.0 / bpm
    sub = 3 if meter == 2 else 2
    bar_len = beat * meter
    n = int((bars * bar_len + 2) * SR)
    loop, shaker, kicks, snares, leak, music = (np.zeros(n) for _ in range(6))
    k, s, h, cb = kick(), snare(), hat(), bell()
    downbeats, beats = [], []
    t0 = 0.5
    steps = meter * sub
    for b in range(bars):
        tb = t0 + b * bar_len
        downbeats.append(tb)
        beats += [tb + j * beat for j in range(meter)]
        changed = change_at is not None and b >= change_at
        for e in range(steps):
            tg = tb + e * beat / sub                     # the loop: on the grid, the same every bar
            if loose:                                    # a percussionist free-styling, never the same
                tg = tb + r.uniform(0, bar_len)
            i = int(round(tg * SR))
            if not fills:
                hit = (r.random() < 0.3) if loose else True
                if hit:
                    loop[i:i + len(cb)] += cb[: n - i] * (1.0 if e % sub == 0 else 0.7)
                if not loose or r.random() < 0.3:
                    shaker[i:i + len(h)] += 0.6 * h[: n - i]
            t = tg + r.normal(0, 0.003)                  # the drummer
            j = int(t * SR)
            if fills:
                if r.random() < 0.3:
                    snares[j:j + len(s)] += s[: n - j] * r.uniform(0.3, 1.0)
                continue
            if e == 0 or (changed and e % sub == 1) or r.random() < 0.15:
                kicks[j:j + len(k)] += k[: n - j]
            if e == sub * (meter - 1) or (changed and e == 1) or r.random() < 0.12 or (b % 4 == 3 and e >= steps // 2):
                snares[j:j + len(s)] += s[: n - j] * r.uniform(0.5, 1.0)
        ch = CHORDS[r.integers(len(CHORDS))]
        tl = np.arange(int(bar_len * SR)) / SR
        i = int(tb * SR)
        tone = sum(np.sin(2 * np.pi * f * tl) for f in ch)
        leak[i:i + len(tl)] += (0.05 * tone)[: n - i]
        music[i:i + len(tl)] += (0.25 * tone)[: n - i]
    st = lambda x: np.stack([x] * 2).astype(np.float32) * 0.3
    drums = st(loop + shaker + kicks + snares + leak)
    # the drum model's hh part holds the shaker; its snare part the snare, the bell and some leak
    perc = L.percussion_from_kit({"hh": st(shaker + 0.3 * leak), "snare": st(loop + snares + 0.7 * leak)})
    alone = st(loop + shaker)
    inst = (drums + np.stack([music] * 2).astype(np.float32)).astype(np.float32)
    return drums, alone, perc, inst, np.array(downbeats), np.array(beats), bar_len


def make_song(tmp_path, meter=4, bpm=120.0, bars=24, change_at=None, fills=False, wobble=0.04, seed=0, loose=False):
    drums, alone, perc, inst, db, bt, bar_len = groove(meter, bpm, bars, change_at, fills, seed, loose)
    out = tmp_path / "out"
    (out / "stems").mkdir(parents=True, exist_ok=True)
    sf.write(out / "stems" / "drums.flac", drums.T, SR, subtype="PCM_24")
    sf.write(out / "stems" / "percussion.flac", perc.T, SR, subtype="PCM_24")
    sf.write(out / "stems" / "instrumental.flac", inst.T, SR, subtype="PCM_24")
    r = np.random.default_rng(seed)
    shift = r.uniform(-wobble, wobble, len(db))            # a beat tracker's bars are never exact
    bt = bt.copy()
    for d0, sh in zip(db, shift):                            # ...and its beats wobble with them
        bt[np.isclose(bt, d0)] += sh
    report = {"downbeats": (db + shift).round(3).tolist(), "beats": bt.round(3).tolist(), "bpm": bpm,
              "meter": meter, "duration_seconds": inst.shape[1] / SR, "steady_tempo": True, "title": "Test song"}
    files = {"stem_drums": "stems/drums.flac", "stem_instrumental": "stems/instrumental.flac",
             "stem_percussion": "stems/percussion.flac"}
    return out, files, report, db, bar_len, alone, drums


def chord_energy(y):
    """Energy at the leaking keyboard's notes."""
    S = np.abs(np.fft.rfft(y))
    f = np.fft.rfftfreq(len(y), 1 / SR)
    notes = sorted({x for c in CHORDS for x in c})
    return sum(float((S[np.abs(f - nf) < 1.5] ** 2).sum()) for nf in notes)


@pytest.mark.parametrize("meter,bpm,ts", [(4, 120.0, "4/4"), (3, 96.0, "3/4"), (2, 66.0, "6/8")])
def test_loops_land_on_the_beat_with_exact_length(tmp_path, meter, bpm, ts):
    out, files, report, true_db, bar_len, *_ = make_song(tmp_path, meter, bpm)
    req = {"sections": [{"name": "Verse", "start": true_db[4], "end": true_db[12], "length": "whole"},
                        {"name": "Chorus", "start": true_db[8], "end": true_db[20], "length": 4}]}
    meta = L.make_live_loops(out, files, report, req, tmp_path / "loops")
    for e in meta["loops"]:
        assert abs(e["start"] - min(true_db, key=lambda t: abs(t - e["start"]))) < 0.006, e   # on a real bar line
        assert e["bars"] == (8 if e["name"] == "Verse" else 4)
        assert abs(e["bpm"] - bpm) / bpm < 0.004, e["bpm"]
        assert e["steady"] and e["time_signature"] == ts
        y, sr = sf.read(tmp_path / "loops" / e["files"]["loop"], dtype="float32", always_2d=True)
        assert sr == 44100
        want = e["bars"] * bar_len                       # a whole number of bars: as exact as hits
        assert abs(len(y) / sr - want) < max(0.003, 0.0005 * want), (len(y) / sr, want)   # played by a person allow
        assert e["status"]["label"] == "good", e
        assert abs(np.abs(y).max() - 10 ** (-1 / 20)) < 0.01                      # brought up to -1 dB peak


def test_the_loop_is_the_percussion_alone(tmp_path):
    """No kick, no snare, no keyboard: only the cowbell and shaker loop that runs through the part."""
    out, files, report, true_db, bar_len, alone, drums = make_song(tmp_path, bars=32)
    req = {"sections": [{"name": "Groove", "start": true_db[8], "end": true_db[24], "length": 8}]}
    e = L.make_live_loops(out, files, report, req, tmp_path / "loops")["loops"][0]
    y, _ = sf.read(tmp_path / "loops" / e["files"]["loop"], dtype="float32", always_2d=True)
    y = y.mean(1)
    a = e["start_sample"]
    t, d = alone[0, a:a + len(y)], drums[0, a:a + len(y)]
    g = np.dot(y, t) / np.dot(t, t)                       # the file's level change
    leak_in = 10 * np.log10(chord_energy(d) / chord_energy(t))
    leak_out = 10 * np.log10(chord_energy(y / g) / chord_energy(t))
    assert leak_in > 6 and leak_out < 2.5, (leak_in, leak_out)     # the keyboard's notes are gone
    other_in = 10 * np.log10(np.sum((d - t) ** 2) / np.sum(t ** 2))         # kick + snare + leak
    other_out = 10 * np.log10(np.sum((y / g - t) ** 2) / np.sum(t ** 2))
    assert other_in > 3 and other_out < -9, (other_in, other_out)  # the drum kit is gone
    low = lambda x: float((np.abs(np.fft.rfft(x))[np.fft.rfftfreq(len(x), 1 / SR) < 120] ** 2).sum())
    assert 10 * np.log10(low(y / g) / low(d)) < -25                    # no kick thump left
    assert np.corrcoef(y, t)[0, 1] > 0.95
    assert e["consistency"] > 0.55 and e["status"]["label"] == "good", e


def test_the_loop_point_continues_the_song():
    """cut_loop: the last sample is the one the song plays just before the first: no click."""
    r = np.random.default_rng(3)
    x = (r.normal(0, 0.1, (2, 5 * SR))).astype(np.float32)
    y = L.cut_loop(x, 1.0, 3.0)
    a = SR
    assert np.allclose(y[:, -1], x[:, a - 1], atol=1e-6) and np.allclose(y[:, 0], x[:, a], atol=1e-6)
    assert np.allclose(y[:, 100:-int(0.011 * SR)], x[:, a + 100:a + y.shape[1] - int(0.011 * SR)])


def test_no_loop_or_a_loose_one_is_said_so(tmp_path):
    out, files, report, true_db, *_ = make_song(tmp_path, loose=True)
    e = L.make_live_loops(out, files, report, {"sections": [{"name": "Loose", "start": true_db[4], "end": true_db[16], "length": 4}]},
                          tmp_path / "loops")["loops"][0]
    assert e["status"]["label"] != "good", e
    out2, files2, report2, db2, *_ = make_song(tmp_path / "fills", fills=True)
    e2 = L.make_live_loops(out2, files2, report2, {"sections": [{"name": "Fills", "start": db2[4], "end": db2[12], "length": 4}]},
                           tmp_path / "loops2")["loops"][0]
    assert e2["status"]["label"] == "none", e2


def test_formats_and_pack(tmp_path):
    out, files, report, true_db, bar_len, *_ = make_song(tmp_path)
    req = {"sections": [{"name": "Intro", "start": true_db[0], "end": true_db[4]},
                        {"name": "Verse", "start": true_db[4], "end": true_db[12]}], "rate": 48000, "bits": 16}
    meta = L.make_live_loops(out, files, report, req, tmp_path / "loops")
    e = meta["loops"][1]
    info = sf.info(tmp_path / "loops" / e["files"]["loop"])
    assert info.samplerate == 48000 and info.subtype == "PCM_16"
    assert abs(info.duration - e["bars"] * bar_len) < 0.003
    with zipfile.ZipFile(tmp_path / "loops" / meta["zip"]) as z:
        names = z.namelist()
    root = "Test song Live Loops/"
    assert any(n.startswith(root + "Loops/02 Verse loop - 1") and abs(float(n.split(" - ")[1].split()[0]) - 120) < 0.1 for n in names)
    assert root + "Metadata/tempo.txt" in names and root + "Metadata/section_information.json" in names
    assert root + "Using these loops in Ableton Live.txt" in names
    info = json.loads((tmp_path / "loops" / root / "Metadata" / "section_information.json").read_text())
    assert info["sample_rate"] == 48000 and info["bit_depth"] == 16 and len(info["loops"]) == 2


def test_tempo_that_moves_is_not_called_steady(tmp_path):
    """A band that speeds up: the loop's BPM is its average and it is not marked steady."""
    t, times = 0.5, []
    for b in range(16 * 4 + 1):
        times.append(t)
        t += 60 / (100 + 30 * b / 64)                    # 100 -> 130 BPM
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
    e = L.make_live_loops(out, files, report, {"sections": [{"name": "All", "start": db[0], "end": db[12]}]},
                          tmp_path / "loops")["loops"][0]
    assert not e["steady"]
    assert "about" in e["files"]["loop"]                     # named as an average, not a fixed tempo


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
    body = {"sections": [{"name": "Verse", "start": true_db[4], "end": true_db[12]}]}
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
    assert loop["bars"] == 8 and loop["status"]["label"] == "good"
    got = c.get(loop["urls"]["loop"])
    assert got.status_code == 200 and got.content[:4] == b"RIFF"
    assert c.get(r["zip_url"]).content[:2] == b"PK"
    bad = loop["urls"]["loop"].replace("sig=", "sig=0")
    assert c.get(bad).status_code == 403                                   # tampered link
    old = loop["urls"]["loop"].split("?")[0] + "?exp=1&sig=" + loop["urls"]["loop"].split("sig=")[1]
    assert c.get(old).status_code == 403                                   # expired link
    again = c.post(f"/api/jobs/{jid}/liveloops", json=body, headers=H).json()
    assert again["id"] == r["id"] and calls == ["liveloops"]               # same request: no second job
    assert c.get(f"/api/jobs/{jid}/liveloops/{r['id']}", headers={"authorization": f"Bearer {toks[1]}"}).status_code in (402, 404)
    bad_req = {**body, "sections": [{"name": "X", "start": 10, "end": 5000}]}
    assert c.post(f"/api/jobs/{jid}/liveloops", json=bad_req, headers=H).status_code == 400


def test_percussion_part_leaves_the_drum_kit_out(tmp_path):
    """render_percussion: from the drum model's pieces, the bell and shaker stay; the kick, the
    snare's noise and body, the toms and the cymbals go."""
    from backend import render
    from tests.synth import kick as K, snare as S, hat as H
    n = 6 * SR
    z = lambda: np.zeros(n)
    kk, sn, bl, sh, cr = z(), z(), z(), z(), z()
    for i in range(12):
        j = int((0.25 + i * 0.5) * SR)
        kk[j:j + len(K())] += K()[: n - j]
        sn[j:j + len(S())] += S()[: n - j]
        bl[j:j + len(bell())] += bell()[: n - j]
        sh[j:j + len(H())] += H()[: n - j]
    cr[SR:2 * SR] = np.random.default_rng(1).normal(0, 0.05, SR)
    st = lambda x: np.stack([x, x]).astype(np.float32) * 0.3
    pieces = {"kick": st(kk), "snare": st(sn + bl), "toms": st(z()), "hh": st(sh), "ride": st(z()), "crash": st(cr)}
    out = tmp_path / "out"
    (out / "stems").mkdir(parents=True)
    sf.write(out / "stems" / "drums.flac", sum(pieces.values()).T, SR, subtype="PCM_24")
    made = render.render_percussion(out, {"stem_drums": "stems/drums.flac"}, separate=lambda x, sr: pieces)
    y, _ = sf.read(out / made["stem_percussion"], dtype="float32", always_2d=True)
    y = y.mean(1)
    want = (st(bl + sh))[0]
    g = np.dot(y, want) / np.dot(want, want)
    assert np.corrcoef(y, want)[0, 1] > 0.9
    assert 10 * np.log10(np.sum((y / g - want) ** 2) / np.sum(want ** 2)) < -8     # kick and snare gone
