"""Accounts, free tier, credits and payments (Paystack faked)."""
import hashlib
import hmac
import json
import sys
import time

sys.path.insert(0, ".")
import pytest
from fastapi.testclient import TestClient

from tests.synth import variant

import backend.accounts as A
from backend.accounts import Accounts, AuthError, Paystack
from backend.webapp import create_app


class FakePaystack(Paystack):
    def __init__(self):
        super().__init__("sk_test_fake")
        self.results = {}

    def initialize(self, email, amount, reference, callback_url, metadata):
        self.last = dict(email=email, amount=amount, reference=reference, callback_url=callback_url)
        return f"https://checkout.paystack.test/{reference}"

    def verify(self, reference):
        r = dict(self.results.get(reference, {"status": "abandoned"}))
        r.setdefault("reference", reference)
        r.setdefault("currency", "GHS")
        return r


def test_signup_login_rules():
    a = Accounts({})
    tok, me = a.signup("Ama", "Ama@Example.com", "longpassword")
    assert me["email"] == "ama@example.com" and me["welcome"] and me["free_songs_left"] == A.FREE_SONGS
    assert a.user_for(tok)["name"] == "Ama"
    with pytest.raises(AuthError):
        a.signup("Ama", "ama@example.com", "anotherpass")  # duplicate
    with pytest.raises(AuthError):
        a.signup("Kofi", "not-an-email", "longpassword")
    with pytest.raises(AuthError):
        a.signup("Kofi", "kofi@example.com", "short")
    with pytest.raises(AuthError):
        a.login("ama@example.com", "wrongpassword")
    tok2, _ = a.login("AMA@example.com", "longpassword")
    assert a.user_for(tok2)
    a.logout(tok2)
    assert a.user_for(tok2) is None
    # the password is never stored as text
    assert "longpassword" not in json.dumps(a.s)


def test_login_attempt_limit():
    a = Accounts({})
    a.signup("Ama", "ama@example.com", "longpassword")
    for _ in range(8):
        with pytest.raises(AuthError):
            a.login("ama@example.com", "nope", "1.2.3.4")
    with pytest.raises(AuthError) as e:
        a.login("ama@example.com", "longpassword", "1.2.3.4")
    assert e.value.status == 429


def test_first_song_free_then_free_songs_and_refunds():
    a = Accounts({})
    tok, _ = a.signup("Ama", "ama@example.com", "longpassword")
    u = a.user_for(tok)
    assert a.charge_song(u, minutes=12) == "welcome"          # first song: everything, any length up to 20
    assert not A.public(a.user_for(tok))["welcome"]
    assert a.charge_song(u, minutes=9) == "free:song"           # any length: only the first 2 minutes get processed
    with pytest.raises(AuthError) as e:                       # but never longer than any song may be
        a.charge_song(u, minutes=A.MAX_MINUTES + 1)
    assert e.value.status == 413
    for _ in range(A.FREE_SONGS - 1):
        assert a.charge_song(u, minutes=4) == "free:song"
    assert A.public(a.user_for(tok))["free_songs_left"] == 0
    with pytest.raises(AuthError) as e:
        a.charge_song(u, minutes=3)
    assert e.value.status == 402 and "free songs" in str(e.value)
    a.refund_song(u["id"], "free:song")                      # a failed song is given back
    assert a.charge_song(u, minutes=3) == "free:song"
    a.refund_song(u["id"], "welcome")
    assert A.public(a.user_for(tok))["welcome"]
    with pytest.raises(AuthError):
        a.charge_song(u, minutes=25)                          # nothing over 20 minutes


def test_payment_credits_once_and_checks_amount():
    a, ps = Accounts({}), FakePaystack()
    tok, _ = a.signup("Ama", "ama@example.com", "longpassword")
    u = a.user_for(tok)
    r = a.start_payment(u, "month", "https://site/paid", ps)
    assert ps.last["amount"] == 4900 and r["authorization_url"].endswith(r["reference"])
    # not paid yet
    assert a.confirm_payment(r["reference"], ps)["status"] == "abandoned"
    assert A.public(a.user_for(tok))["pass_until"] is None
    # underpaid: not credited
    ps.results[r["reference"]] = {"status": "success", "amount": 100, "currency": "GHS"}
    a.confirm_payment(r["reference"], ps)
    assert A.public(a.user_for(tok))["pass_until"] is None
    # paid in full: 30 days, and only once however often it is confirmed
    ps.results[r["reference"]] = {"status": "success", "amount": 4900, "currency": "GHS"}
    for _ in range(3):
        a.confirm_payment(r["reference"], ps)
    days = (A.public(a.user_for(tok))["pass_until"] - time.time()) / 86400
    assert 29.9 < days <= 30 and A.public(a.user_for(tok))["pass_plan"] == "Monthly"


def test_webhook_signature():
    ps = Paystack("sk_test_x")
    body = b'{"event":"charge.success"}'
    legacy = hmac.new(b"sk_test_x", body, hashlib.sha512).hexdigest()
    assert ps.signature_ok(body, {"x-paystack-signature": legacy})
    assert not ps.signature_ok(body, {"x-paystack-signature": "0" * 128})
    t = str(int(time.time()))
    sig = hmac.new(b"whsec_abc", t.encode() + b"." + body, hashlib.sha512).hexdigest()
    assert ps.signature_ok(body, {"paystack-signature": f"t={t},v1=k1:{sig}"}, "whsec_abc")
    old = str(int(time.time()) - 1000)
    sig2 = hmac.new(b"whsec_abc", old.encode() + b"." + body, hashlib.sha512).hexdigest()
    assert not ps.signature_ok(body, {"paystack-signature": f"t={old},v1=k1:{sig2}"}, "whsec_abc")


def real_song(tmp_path, minutes=5):
    import subprocess
    p = tmp_path / f"song{minutes}.mp3"
    if not p.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=f=220:d={minutes * 60}", "-ac", "1", "-ar", "8000",
                        "-b:a", "8k", str(p)], check=True)
    return ("song.mp3", p.read_bytes(), "audio/mpeg")


def test_api_flow(tmp_path):
    store, acc_store, ps = {}, {}, FakePaystack()
    spawned = []
    app = create_app(tmp_path, store, spawn=spawned.append, accounts=Accounts(acc_store), paystack=ps)
    c = TestClient(app)
    song = real_song(tmp_path, 5)
    # uploads need an account
    assert c.post("/api/jobs", files={"file": song}).status_code == 401
    r = c.post("/api/auth/signup", json={"name": "Ama", "email": "ama@example.com", "password": "longpassword"})
    tok = r.json()["token"]
    H = {"authorization": f"Bearer {tok}"}
    me = c.get("/api/me", headers=H).json()
    assert me["me"]["welcome"] and me["payments"] and [p["id"] for p in me["packs"]] == ["month", "year"]
    # first song, then the free songs of the month
    for i in range(1 + A.FREE_SONGS):
        assert c.post("/api/jobs", files={"file": variant(song, i)}, headers=H).status_code == 200
        for j in spawned:                                        # each one finished
            store[j] = {**store[j], "status": "done"}
    r = c.post("/api/jobs", files={"file": variant(song, 50)}, headers=H)
    assert r.status_code == 402 and "free songs" in r.json()["detail"]
    assert len(c.get("/api/my/jobs", headers=H).json()["jobs"]) == 1 + A.FREE_SONGS
    # go yearly
    start = c.post("/api/pay/start", json={"pack": "year"}, headers=H).json()
    ps.results[start["reference"]] = {"status": "success", "amount": 39900, "currency": "GHS"}
    conf = c.get(f"/api/pay/confirm/{start['reference']}", headers=H).json()
    assert conf["status"] == "paid" and conf["pass"] and conf["me"]["pass_plan"] == "Yearly"
    assert c.post("/api/jobs", files={"file": variant(song, 60)}, headers=H).status_code == 200
    assert c.get("/api/me", headers=H).json()["me"]["pass_left"] == A.PASS_CAP - 1
    # a forged webhook is refused
    assert c.post("/api/pay/webhook", content=b'{"event":"charge.success"}',
                  headers={"x-paystack-signature": "bad"}).status_code == 401
    # someone else can't confirm (or see) this payment
    t2 = c.post("/api/auth/signup", json={"name": "Kofi", "email": "kofi@example.com", "password": "longpassword"}).json()["token"]
    assert c.get(f"/api/pay/confirm/{start['reference']}", headers={"authorization": f"Bearer {t2}"}).status_code == 404


def test_plans_stack_and_fair_use():
    a, ps = Accounts({}), FakePaystack()
    tok, _ = a.signup("Ama", "ama@example.com", "longpassword")
    u = a.user_for(tok)
    for pack, amount in (("month", 4900), ("year", 39900)):
        r = a.start_payment(u, pack, "https://site/paid", ps)
        ps.results[r["reference"]] = {"status": "success", "amount": amount, "currency": "GHS"}
        a.confirm_payment(r["reference"], ps)
    days = (A.public(a.user_for(tok))["pass_until"] - time.time()) / 86400
    assert 394.9 < days <= 395                                  # 30 + 365 days
    assert a.charge_song(u, minutes=18) == "pass"                # long songs fine on a plan
    assert A.public(a.user_for(tok))["welcome"]                  # free song still waiting
    user = a.user_for(tok); user["pass_used"] = A.PASS_CAP; a._save(user)
    with pytest.raises(AuthError) as e:
        a.charge_song(u, minutes=3)
    assert e.value.status == 429
    user = a.user_for(tok); user["pass_until"] = time.time() - 1; a._save(user)   # expired
    assert A.public(a.user_for(tok))["pass_until"] is None
    assert a.charge_song(u, minutes=3) == "welcome"


def test_account_details_and_history(tmp_path):
    store, ps = {}, FakePaystack()
    app = create_app(tmp_path, store, spawn=lambda jid: None, accounts=Accounts({}), paystack=ps)
    c = TestClient(app)
    tok = c.post("/api/auth/signup", json={"name": "Ama", "email": "ama@example.com", "password": "longpassword"}).json()["token"]
    H = {"authorization": f"Bearer {tok}"}
    assert c.patch("/api/me", json={"name": "Ama Mensah"}, headers=H).json()["me"]["name"] == "Ama Mensah"
    assert c.patch("/api/me", json={"name": " "}, headers=H).status_code == 400
    assert c.post("/api/me/password", json={"current": "wrong", "new": "newpassword1"}, headers=H).status_code == 403
    assert c.post("/api/me/password", json={"current": "longpassword", "new": "short"}, headers=H).status_code == 400
    r = c.post("/api/me/password", json={"current": "longpassword", "new": "newpassword1"}, headers=H)
    assert r.status_code == 200
    assert c.get("/api/me", headers=H).status_code == 401          # the old session (and other devices) are signed out
    H = {"authorization": f"Bearer {r.json()['token']}"}            # this device carries on
    assert c.get("/api/me", headers=H).status_code == 200
    assert c.post("/api/auth/login", json={"email": "ama@example.com", "password": "newpassword1"}).status_code == 200
    assert c.post("/api/auth/login", json={"email": "ama@example.com", "password": "longpassword"}).status_code == 401
    # a payment shows in the history, once
    start = c.post("/api/pay/start", json={"pack": "month"}, headers=H).json()
    ps.results[start["reference"]] = {"status": "success", "amount": 4900, "currency": "GHS"}
    c.get(f"/api/pay/confirm/{start['reference']}", headers=H); c.get(f"/api/pay/confirm/{start['reference']}", headers=H)
    me = c.get("/api/me", headers=H).json()["me"]
    assert len(me["payments"]) == 1 and me["payments"][0]["amount_ghs"] == 49 and me["payments"][0]["plan"] == "Monthly"
    song = real_song(tmp_path, 1)
    c.post("/api/jobs", files={"file": song}, headers=H)
    assert c.get("/api/me", headers=H).json()["me"]["songs_this_month"] == 1


def test_paystack_refusal_is_explained(monkeypatch):
    """A refused or silent Paystack call becomes a clear message, not a hang or a bare 500."""
    import io, json as _json, urllib.error, urllib.request
    from backend.accounts import Paystack, AuthError
    def refuse(code, msg):
        def f(req, timeout=0):
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(_json.dumps({"status": False, "message": msg}).encode()))
        return f
    p = Paystack("sk_test_x \n")
    monkeypatch.setattr(urllib.request, "urlopen", refuse(400, "Currency not supported by merchant"))
    try:
        p.initialize("a@b.c", 4900, "sl_" + "0" * 20, "https://x/paid", {})
        assert False
    except AuthError as e:
        assert "Currency not supported by merchant" in str(e) and e.status == 502 and "400" in str(e)
    monkeypatch.setattr(urllib.request, "urlopen", refuse(401, "Invalid key"))
    try:
        p.initialize("a@b.c", 4900, "sl_" + "0" * 20, "https://x/paid", {})
        assert False
    except AuthError as e:
        assert "wrong Paystack key" in str(e)
    def slow(req, timeout=0):
        raise urllib.error.URLError(TimeoutError("timed out"))
    monkeypatch.setattr(urllib.request, "urlopen", slow)
    try:
        p.verify("sl_" + "0" * 20)
        assert False
    except AuthError as e:
        assert e.status == 504


def test_paystack_requests_carry_an_app_name(monkeypatch):
    """Paystack's firewall refuses Python's default label, so every request names the app."""
    import json as _json, urllib.request
    from backend.accounts import Paystack
    seen = {}
    class R:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return _json.dumps({"status": True, "data": {"authorization_url": "https://checkout.paystack.com/x"}}).encode()
    def fake(req, timeout=0):
        seen.update({k.lower(): v for k, v in req.header_items()})
        return R()
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    assert Paystack("sk_test_x").initialize("a@b.c", 4900, "sl_" + "0" * 20, "https://x/paid", {}).startswith("https://checkout")
    assert "python-urllib" not in seen.get("user-agent", "python-urllib").lower()
