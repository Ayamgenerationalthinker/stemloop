"""Accounts, the free tier, song credits and Paystack payments.

Storage is any dict-like object (a modal.Dict in the cloud, a dict in tests):
    user:<email>      -> account (password stored only as a salted scrypt hash)
    uid:<id>          -> email
    tok:<token>       -> {"uid", "exp"}            sign-in sessions (30 days)
    pay:<reference>   -> {"uid", "pack", "status"}  each payment is credited once
    fail:<key>        -> {"n", "t"}                 sign-in attempt limiter
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import time

FREE_PER_MONTH = int(os.environ.get("FREE_SONGS_PER_MONTH", 3))
SESSION_DAYS = 30
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Song bundles (price in Ghana cedis). Override with STEMLOOP_PACKS as JSON.
DEFAULT_PACKS = [
    {"id": "p10", "songs": 10, "price_ghs": 25},
    {"id": "p30", "songs": 30, "price_ghs": 60},
    {"id": "p100", "songs": 100, "price_ghs": 150},
]


def packs():
    try:
        return json.loads(os.environ["STEMLOOP_PACKS"])
    except Exception:
        return DEFAULT_PACKS


class AuthError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1, dklen=32).hex()


def _month():
    return time.strftime("%Y-%m", time.gmtime())


def public(user):
    """What the app may see about an account."""
    month = _month()
    used = user.get("free_used", 0) if user.get("free_month") == month else 0
    return {"id": user["id"], "name": user["name"], "email": user["email"],
            "free_left": max(0, FREE_PER_MONTH - used), "free_per_month": FREE_PER_MONTH,
            "credits": user.get("credits", 0)}


class Accounts:
    def __init__(self, store):
        self.s = store

    # ------------------------------------------------------------- sign up / in
    def signup(self, name, email, password):
        name, email = (name or "").strip()[:80], (email or "").strip().lower()
        if not name:
            raise AuthError("Enter your name.")
        if not EMAIL_RE.match(email) or len(email) > 200:
            raise AuthError("Enter a valid email address.")
        if len(password or "") < 8:
            raise AuthError("Use a password of at least 8 characters.")
        if self.s.get(f"user:{email}"):
            raise AuthError("An account with this email already exists. Sign in instead.", 409)
        salt = secrets.token_hex(16)
        user = {"id": secrets.token_hex(12), "name": name, "email": email, "salt": salt,
                "pw": _hash(password, salt), "created": time.time(), "credits": 0,
                "free_month": _month(), "free_used": 0}
        self.s[f"user:{email}"] = user
        self.s[f"uid:{user['id']}"] = email
        return self._session(user), public(user)

    def login(self, email, password, client="x"):
        email = (email or "").strip().lower()
        key = f"fail:{hashlib.sha256((email + client).encode()).hexdigest()[:24]}"
        f = self.s.get(key) or {"n": 0, "t": 0}
        if f["n"] >= 8 and time.time() - f["t"] < 15 * 60:
            raise AuthError("Too many attempts. Wait 15 minutes and try again.", 429)
        user = self.s.get(f"user:{email}")
        ok = bool(user) and hmac.compare_digest(_hash(password or "", user["salt"]), user["pw"])
        if not ok:
            self.s[key] = {"n": (f["n"] + 1) if time.time() - f["t"] < 15 * 60 else 1, "t": time.time()}
            raise AuthError("Wrong email or password.", 401)
        try:
            del self.s[key]
        except Exception:
            pass
        return self._session(user), public(user)

    def _session(self, user):
        tok = secrets.token_urlsafe(32)
        self.s[f"tok:{tok}"] = {"uid": user["id"], "exp": time.time() + SESSION_DAYS * 86400}
        return tok

    def logout(self, token):
        try:
            del self.s[f"tok:{token}"]
        except Exception:
            pass

    def user_for(self, token):
        """The signed-in account for a session token, or None."""
        if not token:
            return None
        t = self.s.get(f"tok:{token}")
        if not t or t["exp"] < time.time():
            return None
        email = self.s.get(f"uid:{t['uid']}")
        return self.s.get(f"user:{email}") if email else None

    def _save(self, user):
        self.s[f"user:{user['email']}"] = user

    def _fresh(self, user):
        return self.s.get(f"user:{user['email']}") or user

    # ------------------------------------------------------------- songs
    def charge_song(self, user):
        """Use one free song this month, else one paid credit. Returns what was used."""
        user = self._fresh(user)
        if user.get("free_month") != _month():
            user["free_month"], user["free_used"] = _month(), 0
        if user["free_used"] < FREE_PER_MONTH:
            user["free_used"] += 1
            used = "free"
        elif user.get("credits", 0) > 0:
            user["credits"] -= 1
            used = "credit"
        else:
            raise AuthError("You've used your free songs for this month. Get more songs to keep going.", 402)
        self._save(user)
        return used

    def refund_song(self, uid, used):
        """Give the song back when processing fails."""
        email = self.s.get(f"uid:{uid}")
        user = self.s.get(f"user:{email}") if email else None
        if not user:
            return
        if used == "free" and user.get("free_month") == _month():
            user["free_used"] = max(0, user["free_used"] - 1)
        elif used == "credit":
            user["credits"] = user.get("credits", 0) + 1
        self._save(user)

    def add_jobs(self, user, job_id):
        user = self._fresh(user)
        user["jobs"] = ([job_id] + user.get("jobs", []))[:200]
        self._save(user)

    # ------------------------------------------------------------- payments
    def start_payment(self, user, pack_id, callback_url, paystack):
        pack = next((p for p in packs() if p["id"] == pack_id), None)
        if not pack:
            raise AuthError("Choose a bundle.")
        ref = f"sl_{secrets.token_hex(10)}"
        self.s[f"pay:{ref}"] = {"uid": user["id"], "pack": pack, "status": "pending", "created": time.time()}
        url = paystack.initialize(email=user["email"], amount=int(round(pack["price_ghs"] * 100)),
                                  reference=ref, callback_url=callback_url,
                                  metadata={"uid": user["id"], "pack": pack["id"]})
        return {"reference": ref, "authorization_url": url}

    def confirm_payment(self, reference, paystack):
        """Ask Paystack whether this payment succeeded; add the songs exactly once."""
        rec = self.s.get(f"pay:{reference}")
        if not rec:
            raise AuthError("Unknown payment.", 404)
        if rec["status"] == "paid":
            return rec
        data = paystack.verify(reference)
        want = int(round(rec["pack"]["price_ghs"] * 100))
        if data.get("status") == "success" and int(data.get("amount", 0)) >= want and data.get("currency", "GHS") == "GHS":
            # mark paid first, so a repeated call can never add the songs twice
            rec = {**rec, "status": "paid", "paid_at": time.time()}
            self.s[f"pay:{reference}"] = rec
            email = self.s.get(f"uid:{rec['uid']}")
            user = self.s.get(f"user:{email}")
            user["credits"] = user.get("credits", 0) + int(rec["pack"]["songs"])
            self._save(user)
        elif data.get("status") in ("failed", "abandoned", "reversed"):
            rec = {**rec, "status": data["status"]}
            self.s[f"pay:{reference}"] = rec
        return rec


class Paystack:
    """Minimal Paystack client (server side only)."""
    BASE = "https://api.paystack.co"

    def __init__(self, secret_key):
        self.key = secret_key

    @property
    def enabled(self):
        return bool(self.key)

    def _req(self, method, path, body=None):
        import urllib.request
        req = urllib.request.Request(self.BASE + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read())

    def initialize(self, email, amount, reference, callback_url, metadata):
        r = self._req("POST", "/transaction/initialize", {
            "email": email, "amount": amount, "currency": "GHS", "reference": reference,
            "callback_url": callback_url, "metadata": metadata})
        if not r.get("status"):
            raise AuthError("Payment couldn't start. Try again.", 502)
        return r["data"]["authorization_url"]

    def verify(self, reference):
        r = self._req("GET", f"/transaction/verify/{reference}")
        return r.get("data") or {}

    def signature_ok(self, raw_body, headers, webhook_secret=""):
        """Paystack-Signature (t=..,v1=..) with the webhook secret, or the legacy x-paystack-signature."""
        new = headers.get("paystack-signature")
        if new and webhook_secret:
            parts = dict(p.split("=", 1) for p in new.split(",") if "=" in p)
            t = parts.get("t", "0")
            if abs(time.time() - int(t)) > 300:
                return False
            mac = hmac.new(webhook_secret.encode(), t.encode() + b"." + raw_body, hashlib.sha512).hexdigest()
            sigs = [v.split(":", 1)[-1] for k, v in (p.split("=", 1) for p in new.split(",") if "=" in p) if k == "v1"]
            return any(hmac.compare_digest(mac, s) for s in sigs)
        legacy = headers.get("x-paystack-signature")
        if legacy and self.key:
            mac = hmac.new(self.key.encode(), raw_body, hashlib.sha512).hexdigest()
            return hmac.compare_digest(mac, legacy)
        return False
