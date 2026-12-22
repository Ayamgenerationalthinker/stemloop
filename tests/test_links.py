"""Adding a song from a share link, and song sections."""
import io
import subprocess
import sys
import urllib.error
from email.message import Message

sys.path.insert(0, ".")
import numpy as np
import pytest
from fastapi.testclient import TestClient

import backend.fetchlink as FL
from backend.accounts import Accounts
from backend.webapp import create_app


def test_share_links_become_download_links():
    assert FL.normalize("https://drive.google.com/file/d/1AbC_d-9/view?usp=sharing") == \
        "https://drive.usercontent.google.com/download?id=1AbC_d-9&export=download&confirm=t"
    assert "dl=1" in FL.normalize("https://www.dropbox.com/scl/fi/xyz/song.mp3?rlkey=k&dl=0")
    assert FL.normalize("example.com/a.mp3") == "https://example.com/a.mp3"
    with pytest.raises(FL.LinkError):
        FL.normalize("https://drive.google.com/drive/folders/abc")


@pytest.mark.parametrize("url", ["http://127.0.0.1/a.mp3", "http://localhost:8000/x", "http://10.0.0.5/a.mp3",
                                 "http://169.254.169.254/latest/meta-data", "file:///etc/passwd", "ftp://x.com/a.mp3"])
def test_private_addresses_refused(url):
    with pytest.raises(FL.LinkError):
        FL.fetch(url, "/tmp/never", {".mp3"}, 10 ** 6)


class FakeResp(io.BytesIO):
    def __init__(self, body, headers):
        super().__init__(body)
        self.headers = Message()
        for k, v in headers.items():
            self.headers[k] = v


class FakeWeb:
    """Answers like a share site: a redirect, then the file."""
    def __init__(self, pages):
        self.pages, self.seen = pages, []

    def open(self, req, timeout=None):
        url = req.full_url
        self.seen.append(url)
        code, headers, body = self.pages[url]
        if code in (301, 302):
            h = Message()
            h["location"] = headers["location"]
            raise urllib.error.HTTPError(url, code, "moved", h, None)
        if code != 200:
            raise urllib.error.HTTPError(url, code, "no", Message(), None)
        return FakeResp(body, headers)


@pytest.fixture
def mp3(tmp_path):
    p = tmp_path / "t.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=f=440:d=3", "-b:a", "64k", str(p)], check=True)
    return p.read_bytes()


def test_add_song_from_link(tmp_path, mp3, monkeypatch):
    monkeypatch.setattr(FL, "_check_host", lambda url: None)  # the fake web lives nowhere
    direct = "https://drive.usercontent.google.com/download?id=SONG1&export=download&confirm=t"
    web = FakeWeb({
        direct: (302, {"location": "https://files.example.com/x"}, b""),
        "https://files.example.com/x": (200, {"content-type": "audio/mpeg",
                                              "content-disposition": 'attachment; filename="Woye Ohene.mp3"'}, mp3),
        "https://example.com/page": (200, {"content-type": "text/html"}, b"<html>"),
        "https://example.com/private.mp3": (403, {}, b""),
    })
    store, spawned = {}, []
    accts = Accounts({})
    c = TestClient(create_app(tmp_path, store, spawn=spawned.append, accounts=accts, link_opener=web))
    tok = c.post("/api/auth/signup", json={"name": "Ama", "email": "ama@example.com", "password": "longpassword"}).json()["token"]
    H = {"authorization": f"Bearer {tok}"}
    assert c.post("/api/jobs/link", json={"url": "https://x.com/a.mp3"}).status_code == 401
    import time as _t
    u = accts.user_for(tok)
    u["pass_until"] = _t.time() + 86400           # adding from a link is part of Unlimited
    accts._save(u)

    r = c.post("/api/jobs/link", json={"url": "https://drive.google.com/file/d/SONG1/view?usp=sharing"}, headers=H)
    assert r.status_code == 200, r.text
    jid = r.json()["jobId"]
    assert spawned == [jid] and store[jid]["filename"] == "Woye Ohene.mp3" and store[jid]["stage"] == "starting"
    assert (tmp_path / "jobs" / jid / "input.mp3").read_bytes() == mp3

    r = c.post("/api/jobs/link", json={"url": "https://example.com/page"}, headers=H)
    assert r.status_code == 400 and "web page" in r.json()["detail"]
    r = c.post("/api/jobs/link", json={"url": "https://example.com/private.mp3"}, headers=H)
    assert r.status_code == 400 and "Anyone with the link" in r.json()["detail"]
    assert len(spawned) == 1  # failed links cost nothing


def test_sections_find_verse_and_chorus():
    from pipeline.sections import detect_sections
    sr, bar = 22050, 2.0
    rng = np.random.default_rng(1)

    def tone(f, n):
        t = np.arange(int(n * sr)) / sr
        return sum(np.sin(2 * np.pi * f * k * t) / k for k in (1, 2, 3)).astype(np.float32)

    plan = [("intro", 8), ("verse", 16), ("chorus", 16), ("verse", 16), ("chorus", 16), ("outro", 8)]
    mix, voc = [], []
    for kind, nbars in plan:
        n = nbars * bar
        base = {"intro": 220, "verse": 196, "chorus": 262, "outro": 220}[kind]
        m = 0.3 * tone(base, n) + 0.3 * tone(base * 1.25, n)
        if kind == "chorus":
            m = m * 2 + 0.05 * rng.standard_normal(len(m)).astype(np.float32)
        v = 0.4 * tone(base * 2, n) if kind in ("verse", "chorus") else np.zeros_like(m)
        mix.append(m + v)
        voc.append(v)
    mix, voc = np.concatenate(mix), np.concatenate(voc)
    dur = len(mix) / sr
    secs = detect_sections(mix, voc, mix - voc, sr, np.arange(0, dur, bar), dur)
    names = [s["name"].split(" ")[0] for s in secs]
    assert names[0] == "Intro" and names[-1] == "Outro"
    assert names.count("Chorus") == 2 and names.count("Verse") == 2, secs
    assert secs[0]["start"] == 0 and abs(secs[-1]["end"] - dur) < 0.01
    ch = [s for s in secs if s["kind"] == "chorus"]
    assert abs(ch[0]["start"] - 48) < 9 and ch[0]["name"] == "Chorus 1"
