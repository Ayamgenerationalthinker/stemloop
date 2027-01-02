"""Production pieces: forgotten password, account deletion, public prices, health, backups."""
import sys
import tarfile
import time

sys.path.insert(0, ".")
from fastapi.testclient import TestClient

from backend import mailer
from backend.accounts import Accounts
from backend.durable import DurableStore, backup
from backend.webapp import create_app
from tests.test_accounts import FakePaystack


def make(tmp_path, monkeypatch, mail=True):
    sent = []
    if mail:
        monkeypatch.setenv("RESEND_API_KEY", "re_test")
        monkeypatch.setenv("MAIL_FROM", "Tunewell <hello@example.com>")
        monkeypatch.setattr(mailer, "send", lambda to, subject, text, html=None: sent.append((to, text)) or True)
    else:
        monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.setenv("SUPPORT_EMAIL", "help@example.com")
    acc = Accounts({})
    app = create_app(tmp_path, {}, spawn=lambda *a: None, accounts=acc, paystack=FakePaystack())
    return TestClient(app), acc, sent


def test_public_info_and_health(tmp_path, monkeypatch):
    c, _, _ = make(tmp_path, monkeypatch)
    i = c.get("/api/info").json()
    assert i["reset_by_email"] and i["packs"] and "support_email" not in i          # the inbox is never shown
    h = c.get("/api/health").json()
    assert h == {"ok": True, "payments": "test", "email": True}


def test_password_reset(tmp_path, monkeypatch):
    c, acc, sent = make(tmp_path, monkeypatch)
    old = c.post("/api/auth/signup", json={"name": "Ama", "email": "ama@example.com", "password": "firstpassword"}).json()["token"]
    # same answer for a real and an unknown email; only the real one gets mail
    a = c.post("/api/auth/forgot", json={"email": "ama@example.com"}).json()
    b = c.post("/api/auth/forgot", json={"email": "nobody@example.com"}).json()
    assert a == b and len(sent) == 1 and sent[0][0] == "ama@example.com"
    link = [w for w in sent[0][1].split() if "/reset?token=" in w][0]
    tok = link.split("token=")[1]
    assert c.post("/api/auth/reset", json={"token": tok, "password": "short"}).status_code == 400
    r = c.post("/api/auth/reset", json={"token": tok, "password": "secondpassword"})
    assert r.status_code == 200 and r.json()["me"]["email"] == "ama@example.com"
    assert c.post("/api/auth/reset", json={"token": tok, "password": "thirdpassword"}).status_code == 400   # once only
    assert c.get("/api/me", headers={"authorization": f"Bearer {old}"}).status_code == 401                 # old devices out
    assert c.post("/api/auth/login", json={"email": "ama@example.com", "password": "secondpassword"}).status_code == 200
    # an expired link does nothing
    t2 = acc.start_reset("ama@example.com")
    for k, v in list(acc.s.items()):
        if k.startswith("reset:"):
            acc.s[k] = {**v, "exp": time.time() - 1}
    assert c.post("/api/auth/reset", json={"token": t2, "password": "fourthpassword"}).status_code == 400
    # limited: 3 emails a day per address
    for _ in range(2):
        c.post("/api/auth/forgot", json={"email": "ama@example.com"})
    assert c.post("/api/auth/forgot", json={"email": "ama@example.com"}).status_code == 429


def test_reset_without_email_points_to_support(tmp_path, monkeypatch):
    c, _, _ = make(tmp_path, monkeypatch, mail=False)
    r = c.post("/api/auth/forgot", json={"email": "ama@example.com"})
    assert r.status_code == 503 and "Contact page" in r.json()["detail"] and "help@example.com" not in r.json()["detail"]
    assert c.get("/api/info").json()["reset_by_email"] is False


def test_delete_account(tmp_path, monkeypatch):
    c, acc, _ = make(tmp_path, monkeypatch)
    tok = c.post("/api/auth/signup", json={"name": "Kofi", "email": "kofi@example.com", "password": "kofipassword"}).json()["token"]
    h = {"authorization": f"Bearer {tok}"}
    assert c.post("/api/me/delete", json={"password": "wrong"}, headers=h).status_code == 403
    assert c.post("/api/me/delete", json={"password": "kofipassword"}, headers=h).status_code == 200
    assert c.get("/api/me", headers=h).status_code == 401
    assert c.post("/api/auth/login", json={"email": "kofi@example.com", "password": "kofipassword"}).status_code == 401
    # the email can sign up again
    assert c.post("/api/auth/signup", json={"name": "Kofi", "email": "kofi@example.com", "password": "kofipassword"}).status_code == 200


def test_daily_backup(tmp_path):
    s = DurableStore({}, tmp_path / "accounts")
    s["user:a@b.c"] = {"id": "1"}
    s["pay:x"] = {"uid": "1"}
    out = backup(tmp_path / "accounts", tmp_path / "backups", keep=2)
    with tarfile.open(out) as t:
        assert len([m for m in t.getmembers() if m.name.endswith(".json")]) == 2
    for d in ("2026-01-01", "2026-01-02", "2026-01-03"):
        (tmp_path / "backups" / f"accounts-{d}.tar.gz").write_bytes(b"x")
    backup(tmp_path / "accounts", tmp_path / "backups", keep=2)
    assert len(list((tmp_path / "backups").glob("accounts-*.tar.gz"))) == 2


def test_contact_message_goes_to_inbox(tmp_path, monkeypatch):
    c, acc, _ = make(tmp_path, monkeypatch)
    got = []
    monkeypatch.setattr(mailer, "forward", lambda to, msg: got.append((to, msg)) or True)
    body = {"name": "Kojo", "email": "kojo@example.com", "topic": "Payment", "message": "My payment didn't show up."}
    assert c.post("/api/contact", json={**body, "email": "nope"}).status_code == 400
    assert c.post("/api/contact", json=body).json() == {"ok": True}
    assert got[0][0] == "help@example.com" and got[0][1]["message"] == "My payment didn't show up."
    kept = [v for k, v in acc.s.items() if k.startswith("msg:")]
    assert kept and kept[0]["sent"] is True
    assert c.post("/api/contact", json={**body, "website": "spam"}).json() == {"ok": True} and len(got) == 1   # robot
    for _ in range(4):
        c.post("/api/contact", json=body)
    assert c.post("/api/contact", json=body).status_code == 429
