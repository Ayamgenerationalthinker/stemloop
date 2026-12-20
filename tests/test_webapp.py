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
from tests.synth import song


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
    A.FREE_MINUTES = 10000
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
    for key in ("loop", "loop_mp3", "loop_click_mp3", "stem_vocals_mp3", "click_song_mp3"):
        assert key in j["urls"], key

    f = client.get(j["urls"]["loop_mp3"] + "&download=My Song - loop.mp3")
    assert f.status_code == 200 and len(f.content) > 10000
    assert "My%20Song%20-%20loop.mp3" in f.headers["content-disposition"]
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
    j = c.get(f"/api/jobs/{r.json()['jobId']}").json()
    assert j["status"] == "error" and j["error"]


def test_daily_limit_and_cleanup(setup):
    client, store, data, mix = setup
    ids = [client.post("/api/jobs", files={"file": ("s.wav", mix, "audio/wav")}).json()["jobId"] for _ in range(2)]
    r = client.post("/api/jobs", files={"file": ("s.wav", mix, "audio/wav")})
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
    assert "My Song - Vocals.mp3" in names and "My Song - Click.mp3" in names, names
    assert client.get(f"/files/{uuid.uuid4().hex}/all.zip").status_code == 404
