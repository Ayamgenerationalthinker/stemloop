import uuid
"""End-to-end test of the web API: upload -> processing -> status -> downloads.
Processing uses synthetic stems so no GPU or model download is needed."""
import io
import sys

sys.path.insert(0, ".")
import pytest
from fastapi.testclient import TestClient

from backend.webapp import create_app, run_job, cleanup
from pipeline.audio import save_wav
from pipeline.process import process
from tests.synth import song, variant


@pytest.fixture
def setup(tmp_path):
    stems, _ = song(bpm=76)
    mix_path = tmp_path / "mix.wav"
    save_wav(mix_path, sum(stems.values()))
    store = {}
    data = tmp_path / "data"

    from tests.test_pipeline import as_stems
    st = as_stems(stems)

    def process_fn(src, out_dir, progress):
        return process(src, out_dir, stems=st, progress=progress)

    from backend.accounts import Accounts
    import backend.accounts as A
    A.FREE_SONGS = 10000
    app = create_app(data, store, spawn=lambda jid: run_job(data, store, jid, process_fn), daily_limit=2,
                     accounts=Accounts({}))
    client = TestClient(app)
    tok = client.post("/api/auth/signup", json={"name": "T", "email": "t@example.com", "password": "longpassword"}).json()["token"]
    client.headers.update({"authorization": f"Bearer {tok}"})
    return client, store, data, mix_path.read_bytes()


def test_full_flow(setup):
    client, store, data, mix = setup
    r = client.post("/api/jobs", files={"file": ("My Song.wav", mix, "audio/wav")})
    assert r.status_code == 200, r.text
    job_id = r.json()["jobId"]

    j = client.get(f"/api/jobs/{job_id}").json()
    assert j["status"] == "done", j
    assert j["report"]["bpm"] == 76.0
    assert j["filename"] == "My Song.wav"
    for key in ("stem_vocals_mp3", "click_song_mp3"):
        assert key in j["urls"], key

    f = client.get(j["urls"]["stem_vocals_mp3"] + "&download=My Song - Vocals.mp3")
    assert f.status_code == 200 and len(f.content) > 10000
    assert "My%20Song%20-%20Vocals.mp3" in f.headers["content-disposition"]
    # the uploaded song is removed after processing
    assert not list((data / "jobs" / job_id).glob("input.*"))


def test_rejections(setup):
    client, store, data, mix = setup
    assert client.post("/api/jobs", files={"file": ("a.exe", b"x", "application/octet-stream")}).status_code == 400
    assert client.post("/api/jobs", files={"file": ("a.mp3", b"", "audio/mpeg")}).status_code == 400
    big = io.BytesIO(b"0" * (50 * 1024 * 1024 + 10))
    assert client.post("/api/jobs", files={"file": ("a.mp3", big, "audio/mpeg")}).status_code == 413
    assert client.get("/api/jobs/not-a-job").status_code == 400
    assert client.get("/api/jobs/" + "0" * 32).status_code == 404
    assert client.get("/files/" + "0" * 32 + "/../../etc/passwd").status_code == 404


def test_bad_audio_reports_error(setup):
    client, store, data, mix = setup
    from backend.accounts import Accounts
    app = create_app(data, store, spawn=lambda jid: run_job(data, store, jid,
                     lambda s, o, p: process(s, o, progress=p)), daily_limit=5, accounts=Accounts({}))
    c = TestClient(app)
    tok = c.post("/api/auth/signup", json={"name": "T", "email": "u@example.com", "password": "longpassword"}).json()["token"]
    c.headers.update({"authorization": f"Bearer {tok}"})
    r = c.post("/api/jobs", files={"file": ("junk.mp3", b"not audio at all", "audio/mpeg")})
    assert r.status_code == 400 and "can read" in r.json()["detail"]      # refused before anyone pays
    assert c.get("/api/me").json()["me"]["welcome"]


def test_daily_limit_and_cleanup(setup):
    client, store, data, mix = setup
    ids = [client.post("/api/jobs", files={"file": variant(("s.wav", mix, "audio/wav"), i)}).json()["jobId"] for i in range(2)]
    r = client.post("/api/jobs", files={"file": variant(("s.wav", mix, "audio/wav"), 5)})
    assert r.status_code == 429
    for i in ids:  # pretend they are 8 days old
        store[i] = {**store[i], "created": 0}
    assert cleanup(data, store) == 2
    assert client.get(f"/api/jobs/{ids[0]}").json()["status"] == "deleted"



def test_zip_and_peaks(setup):
    import io, zipfile
    client, store, data, mix = setup
    job_id = client.post("/api/jobs", files={"file": ("My Song.wav", mix, "audio/wav")}).json()["jobId"]
    j = client.get(f"/api/jobs/{job_id}").json()
    peaks = j["report"]["stem_peaks"]
    assert set(peaks) >= {"vocals", "drums", "bass", "other"} and all(len(v) == 64 for v in peaks.values())
    assert max(max(v) for v in peaks.values()) > 0.99
    z = client.get(j["urls"]["all_zip"])
    assert z.status_code == 200 and "stems.zip" in z.headers["content-disposition"]
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    tag = f"({round(j['report']['bpm'])} BPM - {j['report']['key']})"
    assert f"My Song - Vocals {tag}.mp3" in names and f"My Song - Metronome {tag}.mp3" in names, names
    assert "My Song - Tempo map.mid" in names and "Read me.txt" in names
    assert client.get(f"/files/{uuid.uuid4().hex}/all.zip").status_code == 404


def test_key_change_and_mix_download(tmp_path):
    """A finished song: change key (parts rendered once, then cached) and download a custom mix."""
    import subprocess
    from backend.accounts import Accounts
    from backend.webapp import run_render
    from pipeline.process import process
    from tests.synth import song
    from pipeline.audio import save_wav
    store, data = {}, tmp_path / "data"
    stems, _ = song(bpm=96)
    mix = tmp_path / "Song.wav"
    save_wav(mix, sum(stems.values()))
    from tests.test_pipeline import as_stems
    st = as_stems(stems)
    calls = []

    def spawn_render(kind, job_id, params):
        calls.append(kind)
        run_render(data, store, kind, job_id, params)

    app = create_app(data, store, spawn=lambda jid: run_job(data, store, jid, lambda s, o, p: process(s, o, stems=st, progress=p)),
                     accounts=Accounts({}), spawn_render=spawn_render)
    c = TestClient(app)
    tok = c.post("/api/auth/signup", json={"name": "T", "email": "k@example.com", "password": "longpassword"}).json()["token"]
    c.headers.update({"authorization": f"Bearer {tok}"})
    jid = c.post("/api/jobs", files={"file": ("Song.wav", mix.read_bytes(), "audio/wav")}).json()["jobId"]
    j = c.get(f"/api/jobs/{jid}").json()
    assert j["status"] == "done"

    # up 2 semitones: every mixer part rendered, click untouched
    r = c.post(f"/api/jobs/{jid}/pitch", json={"semitones": 2}).json()
    assert r["status"] == "done"
    urls = r["urls"]
    assert set(urls) >= {"stem_bass_play", "stem_other_play"} and not any("click" in k for k in urls)
    assert "stem_drums_play" not in urls                     # drums have no key: they keep their original file
    f = c.get(urls["stem_bass_play"])
    assert "immutable" in f.headers["cache-control"] and "private" in f.headers["cache-control"]   # never a shared cache
    assert f.status_code == 200 and len(f.content) > 10000
    # the bass really moved up by about 2 semitones
    import numpy as np, io, soundfile as sf
    def spectrum(raw):
        p = tmp_path / "x.audio"; p.write_bytes(raw); w = tmp_path / "x.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(p), "-ac", "1", "-ar", "22050", str(w)], check=True)
        y, sr = sf.read(w)
        return np.fft.rfftfreq(len(y), 1 / sr), np.abs(np.fft.rfft(y))
    fa, sa = spectrum(c.get(j["urls"]["stem_bass_mp3"]).content)
    fb, sb = spectrum(f.content)
    near = lambda fr, sp, hz: sp[(fr > hz * 0.985) & (fr < hz * 1.015)].max()
    band = (fa > 30) & (fa < 400)
    low = fa[band][np.argmax(sa[band] > 0.3 * sa[band].max())]    # the lowest strong bass note
    up = low * 2 ** (2 / 12)
    # that note is now 2 semitones higher, and gone from where it was
    assert near(fb, sb, up) > 0.3 * sb[(fb > 30) & (fb < 400)].max(), low
    assert near(fb, sb, low) < 0.35 * near(fa, sa, low), low
    # asking again doesn't render again
    n = len(calls)
    assert c.post(f"/api/jobs/{jid}/pitch", json={"semitones": 2}).json()["status"] == "done" and len(calls) == n
    assert c.get(f"/api/jobs/{jid}/pitch/2").json()["status"] == "done"
    assert c.post(f"/api/jobs/{jid}/pitch", json={"semitones": 9}).status_code == 400
    # key change is hidden in the app for now: nothing is prepared in advance
    store[jid] = {**store[jid], "paid_with": "pass"}
    assert c.post(f"/api/jobs/{jid}/warm").json()["status"] == "skipped"
    store[jid] = {**store[jid], "paid_with": None}
    import os
    os.environ["TUNEWELL_KEYS"] = "on"
    # the free first song: no keys prepared in advance (that costs GPU time); Unlimited songs get them
    assert c.post(f"/api/jobs/{jid}/warm").json()["status"] == "skipped"
    store[jid] = {**store[jid], "paid_with": "pass"}
    # opening an Unlimited song warms one key up and one down, quietly
    assert c.post(f"/api/jobs/{jid}/warm").json()["status"] == "done"
    assert c.get(f"/api/jobs/{jid}/pitch/-1").json()["status"] == "done"
    # an Unlimited key change also gets the keys next to it ready on the same machine
    assert c.post(f"/api/jobs/{jid}/pitch", json={"semitones": 2}).json()["status"] == "done"
    c.post(f"/api/jobs/{jid}/pitch", json={"semitones": 4})
    for m in (3, 5):
        assert c.get(f"/api/jobs/{jid}/pitch/{m}").json()["status"] == "done"
        n = len(calls)
        assert c.post(f"/api/jobs/{jid}/pitch", json={"semitones": m}).json()["status"] == "done" and len(calls) == n

    # a mix: drums and bass only, down 1, 80% speed, with the click
    body = {"gains": {"drums": 0.9, "bass": 0.7, "click": 0.5, "vocals": 0}, "semitones": -1, "speed": 0.8}
    e = c.post(f"/api/jobs/{jid}/export", json=body).json()
    assert e["status"] == "done" and e["url"].endswith(".mp3")
    m = c.get(e["url"])
    assert m.status_code == 200
    p = tmp_path / "mix.mp3"; p.write_bytes(m.content)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                               capture_output=True, text=True).stdout)
    assert abs(dur - j["report"]["duration_seconds"] / 0.8) < 1.5, dur      # slower song is longer
    assert c.get(f"/api/jobs/{jid}/export/{e['id']}").json()["status"] == "done"
    assert c.post(f"/api/jobs/{jid}/export", json={**body, "speed": 3}).status_code == 400
    assert c.post(f"/api/jobs/{jid}/export", json={**body, "gains": {"drums": 0}}).status_code == 400

    # a key change made with an older sound is made again when asked for next
    rec = dict(store[f"{jid}:pitch:+2"]); rec.pop("v", None); store[f"{jid}:pitch:+2"] = rec
    n = len(calls)
    assert c.post(f"/api/jobs/{jid}/pitch", json={"semitones": 2}).json()["status"] == "done" and len(calls) == n + 1
    assert "v" not in c.get(f"/api/jobs/{jid}/pitch/2").json()

    # a song made before the better metronome gets a new click from its drums when it opens
    os.environ.pop("TUNEWELL_KEYS", None)
    from backend.webapp import CLICK_VERSION
    from pipeline.click import CLICK_VERSION as PIPE_V
    assert store[jid]["report"]["click_v"] == CLICK_VERSION == PIPE_V
    job = dict(store[jid]); job["report"] = {**job["report"], "click_v": 2}       # the previous click
    store[jid] = job
    old_click = c.get(f"/api/jobs/{jid}").json()["urls"]["click_song_play"]
    c.post(f"/api/jobs/{jid}/warm")
    assert "click" in calls
    j2 = c.get(f"/api/jobs/{jid}").json()
    assert j2["report"]["click_v"] == CLICK_VERSION and j2["urls"]["click_song_play"] != old_click
    assert c.get(j2["urls"]["click_song_play"]).status_code == 200
    n = len(calls)
    c.post(f"/api/jobs/{jid}/warm")
    assert "click" not in calls[n:]                           # only once
    # signed out: no renders
    c.headers.pop("authorization")
    assert c.post(f"/api/jobs/{jid}/export", json=body).status_code == 401


def test_site_is_compressed_and_cached(tmp_path):
    site = tmp_path / "site"; (site / "_expo/static/js/web").mkdir(parents=True)
    (site / "index.html").write_text("<html>" + "x" * 5000 + "</html>")
    (site / "_expo/static/js/web/entry-abc.js").write_text("var a=1;" * 2000)
    app = create_app(tmp_path / "d", {}, spawn=lambda j: None, site_dir=site)
    c = TestClient(app)
    r = c.get("/_expo/static/js/web/entry-abc.js", headers={"accept-encoding": "gzip"})
    assert r.headers["content-encoding"] == "gzip" and "immutable" in r.headers["cache-control"]
    assert r.text.startswith("var a=1;")
    r = c.get("/job/123", headers={"accept-encoding": "gzip"})
    assert r.headers["cache-control"] == "no-cache" and r.text.startswith("<html>")
