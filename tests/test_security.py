"""Production safety: durable accounts, sessions, limits, headers, payments credited once."""
import subprocess
import sys
import threading
import time

sys.path.insert(0, ".")
import pytest
from fastapi.testclient import TestClient

from tests.synth import variant

import backend.accounts as A
from backend.accounts import Accounts, AuthError
from backend.durable import DurableStore
from backend.webapp import create_app


class FakePaystack:
    enabled = True

    def __init__(self):
        self.results, self.calls = {}, 0

    def initialize(self, email, amount, reference, callback_url, metadata):
        self.last = dict(callback_url=callback_url)
        return f"https://checkout.paystack.test/{reference}"

    def verify(self, reference):
        self.calls += 1
        time.sleep(0.05)                        # slow enough for two requests to overlap
        return {**self.results.get(reference, {"status": "abandoned"}), "reference": reference, "currency": "GHS"}


@pytest.fixture
def song(tmp_path):
    p = tmp_path / "s.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=f=220:d=60", "-ac", "1", "-ar", "8000", "-b:a", "8k", str(p)], check=True)
    return ("song.mp3", p.read_bytes(), "audio/mpeg")


def test_accounts_survive_the_dict_forgetting(tmp_path):
    cache = {}
    store = DurableStore(cache, tmp_path / "accounts")
    a = Accounts(store)
    tok, _ = a.signup("Ama", "ama@example.com", "longpassword")
    cache.clear()                                # Modal drops entries after 7 idle days
    assert a.user_for(tok)["email"] == "ama@example.com"
    assert a.login("ama@example.com", "longpassword")[0]
    assert "user:ama@example.com" in cache       # read back into the fast copy
    del store["user:ama@example.com"]
    cache.clear()
    assert store.get("user:ama@example.com") is None


def test_sessions_are_stored_hashed(tmp_path):
    raw = {}
    a = Accounts(raw)
    tok, _ = a.signup("Ama", "ama@example.com", "longpassword")
    assert not any(tok in k for k in raw)          # a leaked store can't be used to sign in
    a.logout(tok)
    assert a.user_for(tok) is None


def test_login_guessing_is_limited_across_networks():
    a = Accounts({})
    a.signup("Ama", "ama@example.com", "longpassword")
    for i in range(30):
        with pytest.raises(AuthError):
            a.login("ama@example.com", "wrong", client=f"net{i}")
    with pytest.raises(AuthError) as e:
        a.login("ama@example.com", "longpassword", client="new-network")
    assert e.value.status == 429


def test_disposable_emails_and_huge_passwords_refused():
    a = Accounts({})
    with pytest.raises(AuthError):
        a.signup("X", "x@mailinator.com", "longpassword")
    with pytest.raises(AuthError):
        a.signup("X", "x@example.com", "p" * 500)


def test_payment_credited_once_when_webhook_and_check_race(tmp_path):
    store = DurableStore({}, tmp_path / "acc")
    a, ps = Accounts(store), FakePaystack()
    tok, _ = a.signup("Ama", "ama@example.com", "longpassword")
    ref = a.start_payment(a.user_for(tok), "month", "https://x/paid", ps)["reference"]
    ps.results[ref] = {"status": "success", "amount": 4900}
    ts = [threading.Thread(target=a.confirm_payment, args=(ref, ps)) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    me = A.public(a.user_for(tok))
    assert len(me["payments"]) == 1
    assert 29.9 < (me["pass_until"] - time.time()) / 86400 <= 30
    with pytest.raises(AuthError):
        a.confirm_payment("../../etc", ps)


def test_free_song_spent_once_under_parallel_uploads(tmp_path):
    a = Accounts(DurableStore({}, tmp_path / "acc"))
    tok, _ = a.signup("Ama", "ama@example.com", "longpassword")
    u = a.user_for(tok)
    got = []

    def go():
        try:
            got.append(a.charge_song(u, 15))
        except AuthError:
            got.append("refused")
    ts = [threading.Thread(target=go) for _ in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    from backend.accounts import FREE_SONGS
    assert got.count("welcome") == 1 and got.count("free:song") == min(4, FREE_SONGS)
    assert got.count("refused") == 4 - min(4, FREE_SONGS)


def test_web_limits_and_headers(tmp_path, song, monkeypatch):
    monkeypatch.setenv("FREE_DAILY_MINUTES", "1.5")
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("<html></html>")
    store, ps = {}, FakePaystack()
    c = TestClient(create_app(tmp_path, store, spawn=lambda j: None, accounts=Accounts({}), paystack=ps, site_dir=site))

    page = c.get("/")
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert page.headers["x-content-type-options"] == "nosniff" and page.headers["x-frame-options"] == "DENY"

    # five new accounts per network per day, and a faked forwarding header doesn't help
    toks = []
    for i in range(5):
        r = c.post("/api/auth/signup", json={"name": "A", "email": f"a{i}@example.com", "password": "longpassword"},
                   headers={"x-forwarded-for": f"9.9.9.{i}, 1.2.3.4"})
        toks.append(r.json()["token"])
    r = c.post("/api/auth/signup", json={"name": "A", "email": "a9@example.com", "password": "longpassword"},
               headers={"x-forwarded-for": "8.8.8.8, 1.2.3.4"})
    assert r.status_code == 429

    # a huge upload is refused before it is read
    H = {"authorization": f"Bearer {toks[0]}"}
    r = c.post("/api/jobs", content=b"x", headers={**H, "content-length": str(500 * 1024 * 1024), "content-type": "multipart/form-data; boundary=x"})
    assert r.status_code == 413

    # the free plan has a daily budget for everyone together (1.5 minutes here)
    assert c.post("/api/jobs", files={"file": song}, headers=H).status_code == 200
    assert c.post("/api/jobs", files={"file": song}, headers={"authorization": f"Bearer {toks[1]}"}).status_code == 200
    r = c.post("/api/jobs", files={"file": song}, headers={"authorization": f"Bearer {toks[2]}"})
    assert r.status_code == 503 and "Unlimited" in r.json()["detail"]

    # payments only return to our own site
    c.post("/api/pay/start", json={"pack": "month", "return_url": "https://evil.example/paid"}, headers=H)
    assert ps.last["callback_url"] == "http://testserver/paid"


def test_too_many_songs_at_once(tmp_path, song):
    store, acc = {}, Accounts({})
    c = TestClient(create_app(tmp_path, store, spawn=lambda j: None, accounts=acc))
    tok = c.post("/api/auth/signup", json={"name": "A", "email": "a@example.com", "password": "longpassword"}).json()["token"]
    user = acc.user_for(tok)
    user["pass_until"] = time.time() + 86400        # Unlimited, so only the at-once limit applies
    acc._save(user)
    H = {"authorization": f"Bearer {tok}"}
    for i in range(3):
        assert c.post("/api/jobs", files={"file": variant(song, i)}, headers=H).status_code == 200
    r = c.post("/api/jobs", files={"file": variant(song, 9)}, headers=H)
    assert r.status_code == 429 and "Wait for one to finish" in r.json()["detail"]
