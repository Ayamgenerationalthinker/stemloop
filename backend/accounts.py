"""Accounts, the free tier, song credits and Paystack payments.

Storage is any dict-like object (a modal.Dict in the cloud, a dict in tests):
    user:<email>      -> account (password stored only as a salted scrypt hash)
    uid:<id>          -> email
    tok:<sha256(token)> -> {"uid", "exp", "iat"}    sign-in sessions (30 days); only a hash is kept
    pay:<reference>   -> {"uid", "pack", "status"}  each payment is credited once
    fail:<key>        -> {"n", "t"}                 sign-in attempt limiter
    reset:<sha256(token)> -> {"email", "exp"}       password-reset links (30 minutes, used once)
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import time

# (vocals and the rest only, up to FREE_SONG_MAX minutes each). Paid plans: everything, for a month or a year.
# of audio each calendar month. Paid plans: unlimited for a month or a year.
FREE_SONGS = int(os.environ.get("FREE_SONGS_PER_MONTH", 3))         # free plan: songs a month after the first
FREE_SONG_MAX = float(os.environ.get("FREE_SONG_MAX_MINUTES", 20))   # free songs: any length is accepted...
PREVIEW_SECONDS = int(os.environ.get("FREE_PREVIEW_SECONDS", 120))   # ...but only the first 2 minutes are processed
MAX_MINUTES = float(os.environ.get("MAX_MINUTES", 20))             # any song: up to 20 minutes
PASS_CAP = int(os.environ.get("PASS_SONG_CAP", 60))               # fair use: songs per calendar month
UNKNOWN_MINUTES = 5.0                                              # if a file's length can't be read
SESSION_DAYS = 30
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# What people can buy (prices in Ghana cedis). Override with STEMLOOP_PACKS as JSON.
# A plan is paid once and gives unlimited songs for `days` days. Nothing renews by itself,
# so it works with mobile money; buying again adds the days on top.
DEFAULT_PACKS = [
    {"id": "month", "kind": "pass", "days": 30, "price_ghs": 49, "name": "Monthly"},
    {"id": "year", "kind": "pass", "days": 365, "price_ghs": 399, "name": "Yearly"},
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


def pass_active(user, now=None):
    return (user.get("pass_until") or 0) > (now or time.time())


def _free_used(user):
    return user.get("free_songs", 0) if user.get("free_month") == _month() else 0


def _pass_used(user):
    return user.get("pass_used", 0) if user.get("pass_month") == _month() else 0


def public(user):
    """What the app may see about an account."""
    active = pass_active(user)
    return {"id": user["id"], "name": user["name"], "email": user["email"],
            "welcome": not user.get("welcome_used", False),
            "free_songs_left": max(0, FREE_SONGS - _free_used(user)), "free_songs_per_month": FREE_SONGS,
            "free_max_minutes": FREE_SONG_MAX, "max_minutes": MAX_MINUTES, "preview_seconds": PREVIEW_SECONDS,
            "credits": user.get("credits", 0),
            "pass_until": user.get("pass_until") if active else None,
            "pass_plan": user.get("pass_plan") if active else None,
            "pass_left": max(0, PASS_CAP - _pass_used(user)) if active else 0,
            "songs_this_month": user.get("songs_count", 0) if user.get("songs_month") == _month() else 0,
            "member_since": user.get("created"),
            "payments": list(reversed(user.get("payments", [])))[:20]}


def _tok_key(token):
    return "tok:" + hashlib.sha256(token.encode()).hexdigest()


# throwaway inboxes used to farm free minutes
DISPOSABLE = {"mailinator.com", "guerrillamail.com", "10minutemail.com", "tempmail.com", "temp-mail.org", "yopmail.com",
              "trashmail.com", "sharklasers.com", "getnada.com", "dispostable.com", "maildrop.cc", "throwawaymail.com",
              "fakeinbox.com", "mailnesia.com", "tempmailo.com", "emailondeck.com", "mohmal.com", "minuteinbox.com"}


class Accounts:
    def __init__(self, store):
        self.s = store

    # a short lock per account, so two requests at once can't both spend the same free song
    def _lock(self, name):
        claim = getattr(self.s, "claim", None)
        if not claim:
            return lambda: None
        for _ in range(40):
            if claim(f"lock:{name}"):
                return lambda: self.s.release(f"lock:{name}")
            time.sleep(0.05)
        raise AuthError("We're busy with your last request. Try again in a moment.", 409)

    # ------------------------------------------------------------- sign up / in
    def signup(self, name, email, password):
        name, email = (name or "").strip()[:80], (email or "").strip().lower()
        if not name:
            raise AuthError("Enter your name.")
        if not EMAIL_RE.match(email) or len(email) > 200:
            raise AuthError("Enter a valid email address.")
        if email.rsplit("@", 1)[1] in DISPOSABLE:
            raise AuthError("Use your own email address, not a temporary one.")
        if len(password or "") < 8:
            raise AuthError("Use a password of at least 8 characters.")
        if len(password) > 200:
            raise AuthError("Use a password of 200 characters or fewer.")
        if self.s.get(f"user:{email}"):
            raise AuthError("An account with this email already exists. Sign in instead.", 409)
        salt = secrets.token_hex(16)
        user = {"id": secrets.token_hex(12), "name": name, "email": email, "salt": salt,
                "pw": _hash(password, salt), "created": time.time(), "credits": 0,
                "free_month": _month(), "free_songs": 0, "welcome_used": False}
        self.s[f"user:{email}"] = user
        self.s[f"uid:{user['id']}"] = email
        return self._session(user), public(user)

    def login(self, email, password, client="x"):
        email = (email or "").strip().lower()
        key = f"fail:{hashlib.sha256((email + client).encode()).hexdigest()[:24]}"
        f = self.s.get(key) or {"n": 0, "t": 0}
        # also per account from anywhere, so guessing from many networks doesn't help
        gkey = f"fail:{hashlib.sha256(email.encode()).hexdigest()[:24]}"
        g = self.s.get(gkey) or {"n": 0, "t": 0}
        if (f["n"] >= 8 and time.time() - f["t"] < 15 * 60) or (g["n"] >= 30 and time.time() - g["t"] < 60 * 60):
            raise AuthError("Too many attempts. Wait 15 minutes and try again.", 429)
        user = self.s.get(f"user:{email}")
        ok = bool(user) and len(password or "") <= 200 and hmac.compare_digest(_hash(password or "", user["salt"]), user["pw"])
        if not ok:
            self.s[key] = {"n": (f["n"] + 1) if time.time() - f["t"] < 15 * 60 else 1, "t": time.time()}
            self.s[gkey] = {"n": (g["n"] + 1) if time.time() - g["t"] < 60 * 60 else 1, "t": time.time()}
            raise AuthError("Wrong email or password.", 401)
        try:
            del self.s[key]
        except Exception:
            pass
        return self._session(user), public(user)

    def _session(self, user):
        tok = secrets.token_urlsafe(32)
        self.s[_tok_key(tok)] = {"uid": user["id"], "exp": time.time() + SESSION_DAYS * 86400, "iat": time.time()}
        return tok

    def logout(self, token):
        for k in (_tok_key(token or ""), f"tok:{token}"):
            try:
                del self.s[k]
            except Exception:
                pass

    def user_for(self, token):
        """The signed-in account for a session token, or None."""
        if not token:
            return None
        if len(token) > 200:
            return None
        t = self.s.get(_tok_key(token)) or self.s.get(f"tok:{token}")   # older sessions kept the raw token
        if not t or t["exp"] < time.time():
            return None
        email = self.s.get(f"uid:{t['uid']}")
        user = self.s.get(f"user:{email}") if email else None
        if user and t.get("iat", 0) < user.get("pw_at", 0):            # signed out by a password change
            return None
        return user

    def _save(self, user):
        self.s[f"user:{user['email']}"] = user

    def _fresh(self, user):
        return self.s.get(f"user:{user['email']}") or user

    # ------------------------------------------------------------- songs
    def charge_song(self, user, minutes=None):
        """Pay for one song. Order: a paid plan, the first free song, free minutes this month,
        then any older paid songs. Returns what was used (to give it back if the song fails)."""
        unlock = self._lock(user["id"])
        try:
            return self._charge(self._fresh(user), minutes)
        finally:
            unlock()

    def _charge(self, user, minutes):
        mins = float(minutes) if minutes else UNKNOWN_MINUTES
        if mins > MAX_MINUTES:
            raise AuthError(f"Songs can be up to {MAX_MINUTES:g} minutes long.", 413)
        cost = round(max(0.5, mins), 1)
        if user.get("free_month") != _month():
            user["free_month"], user["free_songs"] = _month(), 0
        if pass_active(user):
            if user.get("pass_month") != _month():
                user["pass_month"], user["pass_used"] = _month(), 0
            if user["pass_used"] >= PASS_CAP:
                raise AuthError(f"You've processed {PASS_CAP} songs this month, the fair-use limit. It resets next month.", 429)
            user["pass_used"] += 1
            used = "pass"
        elif not user.get("welcome_used", False):
            user["welcome_used"] = True
            used = "welcome"
        elif user.get("credits", 0) > 0:
            user["credits"] -= 1
            used = "credit"
        elif user.get("free_songs", 0) >= FREE_SONGS:
            raise AuthError(f"You've used your {FREE_SONGS} free songs this month. Go Unlimited to keep going.", 402)
        else:
            user["free_songs"] = user.get("free_songs", 0) + 1
            used = "free:song"
        if user.get("songs_month") != _month():
            user["songs_month"], user["songs_count"] = _month(), 0
        user["songs_count"] += 1
        self._save(user)
        return used

    def has_paid(self, user):
        user = self._fresh(user)
        return pass_active(user) or user.get("credits", 0) > 0

    def refund_song(self, uid, used):
        """Give the song back when processing fails."""
        unlock = self._lock(uid)
        try:
            self._refund(uid, used)
        finally:
            unlock()

    def _refund(self, uid, used):
        email = self.s.get(f"uid:{uid}")
        user = self.s.get(f"user:{email}") if email else None
        if not user:
            return
        if used == "welcome":
            user["welcome_used"] = False
        elif used.startswith("free:") and user.get("free_month") == _month():
            user["free_songs"] = max(0, user.get("free_songs", 0) - 1)
        elif used == "credit":
            user["credits"] = user.get("credits", 0) + 1
        elif used == "pass" and user.get("pass_month") == _month():
            user["pass_used"] = max(0, user.get("pass_used", 0) - 1)
        self._save(user)

    def set_name(self, user, name):
        name = (name or "").strip()[:80]
        if not name:
            raise AuthError("Enter your name.")
        user = self._fresh(user)
        user["name"] = name
        self._save(user)
        return user

    def change_password(self, user, current, new):
        user = self._fresh(user)
        if not hmac.compare_digest(_hash(current or "", user["salt"]), user["pw"]):
            raise AuthError("Your current password isn't right.", 403)
        if len(new or "") < 8:
            raise AuthError("Use a new password of at least 8 characters.")
        if len(new) > 200:
            raise AuthError("Use a password of 200 characters or fewer.")
        user["salt"] = secrets.token_hex(16)
        user["pw"] = _hash(new, user["salt"])
        user["pw_at"] = time.time()            # every other device is signed out
        self._save(user)
        return self._session(user)             # this device stays signed in

    # ------------------------------------------------------------- forgotten password
    RESET_MINUTES = 30

    def start_reset(self, email):
        """A one-time link token for this account, or None when there is no such account
        (the caller says the same thing either way, so nobody can test which emails have accounts)."""
        email = (email or "").strip().lower()
        user = self.s.get(f"user:{email}") if EMAIL_RE.match(email) else None
        if not user:
            return None
        tok = secrets.token_urlsafe(32)
        self.s[f"reset:{hashlib.sha256(tok.encode()).hexdigest()}"] = {"email": email, "exp": time.time() + self.RESET_MINUTES * 60}
        return tok

    def finish_reset(self, token, new):
        key = f"reset:{hashlib.sha256((token or '').encode()).hexdigest()}"
        rec = self.s.get(key) if token and len(token) <= 200 else None
        if not rec or rec["exp"] < time.time():
            raise AuthError("This link has expired or was already used. Ask for a new one.", 400)
        if len(new or "") < 8:
            raise AuthError("Use a password of at least 8 characters.")
        if len(new) > 200:
            raise AuthError("Use a password of 200 characters or fewer.")
        user = self.s.get(f"user:{rec['email']}")
        try:
            del self.s[key]                        # a link works once
        except Exception:
            pass
        if not user:
            raise AuthError("This link has expired or was already used. Ask for a new one.", 400)
        user["salt"] = secrets.token_hex(16)
        user["pw"] = _hash(new, user["salt"])
        user["pw_at"] = time.time()                # every device signed in before is signed out
        self._save(user)
        return self._session(user), public(user)

    def delete_account(self, user, password):
        """The person deletes their account: sign-in details and song list go. Payment records stay
        (they are the business's accounts), without the person's name or email."""
        user = self._fresh(user)
        if not hmac.compare_digest(_hash(password or "", user["salt"]), user["pw"]):
            raise AuthError("Your password isn't right.", 403)
        for k in (f"user:{user['email']}", f"uid:{user['id']}"):
            try:
                del self.s[k]
            except Exception:
                pass
        return user.get("jobs", [])

    def add_jobs(self, user, job_id):
        unlock = self._lock(user["id"])
        try:
            user = self._fresh(user)
            user["jobs"] = ([job_id] + user.get("jobs", []))[:200]
            self._save(user)
        finally:
            unlock()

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
        """Ask Paystack whether this payment succeeded; add the plan exactly once, even when the
        webhook and the person's own check arrive at the same moment."""
        if not re.match(r"^sl_[0-9a-f]{20}$", reference or ""):
            raise AuthError("Unknown payment.", 404)
        unlock = self._lock(f"pay:{reference}")
        try:
            return self._confirm(reference, paystack)
        finally:
            unlock()

    def _confirm(self, reference, paystack):
        rec = self.s.get(f"pay:{reference}")
        if not rec:
            raise AuthError("Unknown payment.", 404)
        if rec["status"] == "paid":
            return rec
        data = paystack.verify(reference)
        want = int(round(rec["pack"]["price_ghs"] * 100))
        ok = (data.get("status") == "success" and int(data.get("amount", 0)) >= want and data.get("currency") == "GHS"
              and data.get("reference") == reference)
        if ok:
            # mark paid first, so a repeated call can never add the songs twice
            rec = {**rec, "status": "paid", "paid_at": time.time()}
            self.s[f"pay:{reference}"] = rec
            email = self.s.get(f"uid:{rec['uid']}")
            unlock = self._lock(rec["uid"])
            try:
                self._credit(self.s.get(f"user:{email}"), rec, reference)
            finally:
                unlock()
        elif data.get("status") in ("failed", "abandoned", "reversed"):
            rec = {**rec, "status": data["status"]}
            self.s[f"pay:{reference}"] = rec
        return rec

    def _credit(self, user, rec, reference):
        pack = rec["pack"]
        if pack.get("kind") == "pass":
            now = time.time()
            if not pass_active(user, now):  # a new plan starts now
                user["pass_until"] = now
            user["pass_until"] = user["pass_until"] + int(pack.get("days", 30)) * 86400
            user["pass_plan"] = pack.get("name") or pack["id"]
            user.setdefault("payments", []).append({"ref": reference, "plan": user["pass_plan"],
                "amount_ghs": pack["price_ghs"], "paid_at": time.time(), "until": user["pass_until"]})
            user["payments"] = user["payments"][-50:]
            try:                                   # this month's takings: paying users get machine time from them
                k = f"revenue:{_month()}"
                self.s[k] = round(float(self.s.get(k, 0) or 0) + float(pack["price_ghs"]), 2)
            except Exception:
                pass
        else:
            user["credits"] = user.get("credits", 0) + int(pack["songs"])
        self._save(user)


class Paystack:
    """Minimal Paystack client (server side only)."""
    BASE = "https://api.paystack.co"

    def __init__(self, secret_key):
        self.key = secret_key

    @property
    def enabled(self):
        return bool(self.key)

    def _req(self, method, path, body=None):
        """Call Paystack. If Paystack refuses (a wrong key, a currency the business can't take) or
        doesn't answer, say why in plain words instead of failing silently."""
        import urllib.request, urllib.error, socket
        req = urllib.request.Request(self.BASE + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {self.key.strip()}", "Content-Type": "application/json",
                                              # Paystack's firewall turns away Python's default "Python-urllib" label
                                              "User-Agent": "Tunewell/1.0 (+https://princefiebor10--stemloop-web.us-east.modal.run)",
                                              "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raw = b""
            try:
                raw = e.read()
                msg = json.loads(raw).get("message") or ""
            except Exception:
                msg = ""
            print("paystack refused", method, path, e.code, msg or raw[:300])
            if e.code == 401:
                raise AuthError("Payments are set up with a wrong Paystack key. The site owner needs to check it.", 502)
            if not msg and e.code == 403:
                raise AuthError("Paystack blocked the request (error 403). Try again in a minute.", 502)
            raise AuthError(f"Paystack said: {msg or 'the payment could not start'} (error {e.code}).", 502)
        except (urllib.error.URLError, socket.timeout, TimeoutError) as e:
            print("paystack unreachable", method, path, repr(e))
            raise AuthError("Paystack didn't answer. Try again in a minute.", 504)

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
