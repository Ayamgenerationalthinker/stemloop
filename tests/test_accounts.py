"""Accounts, free tier, credits and payments (Paystack faked)."""
import hashlib
import hmac
import json
import sys
import time

sys.path.insert(0, ".")
import pytest
from fastapi.testclient import TestClient

from backend.accounts import Accounts, AuthError, Paystack, FREE_PER_MONTH
from backend.webapp import create_app


class FakePaystack(Paystack):
    def __init__(self):
        super().__init__("sk_test_fake")
        self.results = {}

    def initialize(self, email, amount, reference, callback_url, metadata):
        self.last = dict(email=email, amount=amount, reference=reference, callback_url=callback_url)
        return f"https://checkout.paystack.test/{reference}"

    def verify(self, reference):
        return self.results.get(reference, {"status": "abandoned"})


def test_signup_login_rules():
    a = Accounts({})
    tok, me = a.signup("Ama", "Ama@Example.com", "longpassword")
    assert me["email"] == "ama@example.com" and me["free_left"] == FREE_PER_MONTH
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


def test_free_tier_credits_and_refund():
    a = Accounts({})
    tok, _ = a.signup("Ama", "ama@example.com", "longpassword")
    u = a.user_for(tok)
    for _ in range(FREE_PER_MONTH):
        assert a.charge_song(u) == "free"
    with pytest.raises(AuthError) as e:
        a.charge_song(u)
    assert e.value.status == 402
    a.refund_song(u["id"], "free")
    assert a.charge_song(u) == "free"


def test_payment_credits_once_and_checks_amount():
    a, ps = Accounts({}), FakePaystack()
    tok, _ = a.signup("Ama", "ama@example.com", "longpassword")
    u = a.user_for(tok)
    r = a.start_payment(u, "p15", "https://site/paid", ps)
    assert ps.last["amount"] == 2500 and r["authorization_url"].endswith(r["reference"])
    # not paid yet
    assert a.confirm_payment(r["reference"], ps)["status"] == "abandoned"
    assert a.user_for(tok)["credits"] == 0
    # underpaid: not credited
    ps.results[r["reference"]] = {"status": "success", "amount": 100, "currency": "GHS"}
    a.confirm_payment(r["reference"], ps)
    assert a.user_for(tok)["credits"] == 0
    # paid in full: credited, and only once however often it is confirmed
    ps.results[r["reference"]] = {"status": "success", "amount": 2500, "currency": "GHS"}
    for _ in range(3):
        a.confirm_payment(r["reference"], ps)
    assert a.user_for(tok)["credits"] == 15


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


def test_api_flow(tmp_path):
    store, acc_store, ps = {}, {}, FakePaystack()
    spawned = []
    app = create_app(tmp_path, store, spawn=spawned.append, accounts=Accounts(acc_store), paystack=ps)
    c = TestClient(app)
    song = ("song.mp3", b"ID3" + b"0" * 5000, "audio/mpeg")
    # uploads need an account
    assert c.post("/api/jobs", files={"file": song}).status_code == 401
    r = c.post("/api/auth/signup", json={"name": "Ama", "email": "ama@example.com", "password": "longpassword"})
    tok = r.json()["token"]
    H = {"authorization": f"Bearer {tok}"}
    me = c.get("/api/me", headers=H).json()
    assert me["me"]["free_left"] == FREE_PER_MONTH and me["payments"] and len(me["packs"]) == 3
    for _ in range(FREE_PER_MONTH):
        assert c.post("/api/jobs", files={"file": song}, headers=H).status_code == 200
    r = c.post("/api/jobs", files={"file": song}, headers=H)
    assert r.status_code == 402 and "free songs" in r.json()["detail"]
    assert len(c.get("/api/my/jobs", headers=H).json()["jobs"]) == FREE_PER_MONTH
    # buy 5 songs
    start = c.post("/api/pay/start", json={"pack": "p5"}, headers=H).json()
    ps.results[start["reference"]] = {"status": "success", "amount": 1000, "currency": "GHS"}
    conf = c.get(f"/api/pay/confirm/{start['reference']}", headers=H).json()
    assert conf["status"] == "paid" and conf["me"]["credits"] == 5
    assert c.post("/api/jobs", files={"file": song}, headers=H).status_code == 200
    assert c.get("/api/me", headers=H).json()["me"]["credits"] == 4
    # a forged webhook is refused
    assert c.post("/api/pay/webhook", content=b'{"event":"charge.success"}',
                  headers={"x-paystack-signature": "bad"}).status_code == 401
    # someone else can't confirm (or see) this payment
    t2 = c.post("/api/auth/signup", json={"name": "Kofi", "email": "kofi@example.com", "password": "longpassword"}).json()["token"]
    assert c.get(f"/api/pay/confirm/{start['reference']}", headers={"authorization": f"Bearer {t2}"}).status_code == 404


def test_unlimited_pass_and_length_limits(monkeypatch):
    import backend.accounts as A
    a, ps = Accounts({}), FakePaystack()
    tok, _ = a.signup("Ama", "ama@example.com", "longpassword")
    u = a.user_for(tok)
    # a 10-minute song can't use a free song
    with pytest.raises(AuthError) as e:
        a.charge_song(u, minutes=10)
    assert e.value.status == 402 and "6 minutes" in str(e.value)
    # nothing over 20 minutes
    with pytest.raises(AuthError):
        a.charge_song(u, minutes=25)
    # buy the pass: unlimited for 30 days, free songs untouched
    r = a.start_payment(u, "unl30", "https://site/paid", ps)
    assert ps.last["amount"] == 4900
    ps.results[r["reference"]] = {"status": "success", "amount": 4900, "currency": "GHS"}
    a.confirm_payment(r["reference"], ps); a.confirm_payment(r["reference"], ps)
    me = A.public(a.user_for(tok))
    assert 29.9 < (me["pass_until"] - time.time()) / 86400 <= 30 and me["pass_left"] == A.PASS_CAP
    assert a.charge_song(u, minutes=10) == "pass"
    assert A.public(a.user_for(tok))["free_left"] == A.FREE_PER_MONTH
    a.refund_song(u["id"], "pass")
    assert A.public(a.user_for(tok))["pass_left"] == A.PASS_CAP
    # buying again while active adds 30 more days
    r2 = a.start_payment(u, "unl30", "https://site/paid", ps)
    ps.results[r2["reference"]] = {"status": "success", "amount": 4900, "currency": "GHS"}
    a.confirm_payment(r2["reference"], ps)
    assert 59.9 < (A.public(a.user_for(tok))["pass_until"] - time.time()) / 86400 <= 60
    # fair-use cap, then back to free songs
    user = a.user_for(tok); user["pass_used"] = A.PASS_CAP; a._save(user)
    assert a.charge_song(u, minutes=3) == "free"
    # an expired pass does nothing
    user = a.user_for(tok); user["pass_until"] = time.time() - 1; user["pass_used"] = 0; a._save(user)
    assert A.public(a.user_for(tok))["pass_until"] is None
