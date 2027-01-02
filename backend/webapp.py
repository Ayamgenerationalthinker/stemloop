"""StemLoop web API (FastAPI). Plain Python so it can be tested without Modal.

    POST /api/jobs            upload a song (multipart field "file") -> {"jobId"}
    GET  /api/jobs/{id}       status, progress, report and download links
    GET  /files/{id}/{path}   a result file (?download=<name> to save with that name)
    /                         the website (static files)

`store` is any dict-like object (modal.Dict in the cloud, a dict in tests).
`spawn(job_id)` starts processing in the background.
`reload()` / `commit()` sync the shared file volume (no-ops locally).
"""
import hashlib
import json
import os
import re
import shutil
import time
import traceback
import uuid
from pathlib import Path

from fastapi import Body, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

ALLOWED = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus"}
MAX_BYTES = 50 * 1024 * 1024
UUID_RE = re.compile(r"^[0-9a-f]{32}$")


def _nop():
    pass


# ---- monthly compute budget (keeps Modal inside its free monthly credits) --------------------
# Rough cost of each kind of work on a T4 GPU / CPU machines, in US dollars. Estimates, on purpose
# a little high: they only decide when to pause new work, never what anyone is charged.
COST = {"song_base": 0.012, "song_per_min": 0.007, "voices_per_min": 0.004, "pitch": 0.008,
        "warm": 0.016, "export": 0.004}
BUDGET_FREE = float(os.environ.get("BUDGET_FREE_USD", 12))    # free songs pause at this much a month
BUDGET_ALL = float(os.environ.get("BUDGET_TOTAL_USD", 25))    # new songs for everyone pause here...
REVENUE_SHARE = float(os.environ.get("BUDGET_REVENUE_SHARE", 0.5))  # ...plus this share of the month's takings,
GHS_USD = float(os.environ.get("GHS_USD", 0.065))                   # for paying users, so paying users never hit it


def _month_key(kind):
    return f"spend:{time.strftime('%Y-%m', time.gmtime())}:{kind}"


def spend(store, usd, free):
    """Add an estimated cost to this month's totals (all work, and free-plan work)."""
    try:
        store[_month_key("all")] = round(store.get(_month_key("all"), 0.0) + usd, 4)
        if free:
            store[_month_key("free")] = round(store.get(_month_key("free"), 0.0) + usd, 4)
    except Exception as e:                      # bookkeeping must never break the work itself
        print("spend write failed", repr(e))


def budget_left(store, free, revenue_ghs=0.0):
    """None when there's room this month; otherwise the message to show. Free songs stop at the
    free budget; paid songs may use the base budget plus half of what people paid this month."""
    room = BUDGET_ALL + (0 if free else REVENUE_SHARE * float(revenue_ghs or 0) * GHS_USD)
    if store.get(_month_key("all"), 0.0) >= room:
        return "New songs are paused for the rest of this month. Your songs already here still work."
    if free and store.get(_month_key("free"), 0.0) >= BUDGET_FREE:
        return "Free songs are full this month. Go Unlimited to keep going, or come back on the 1st."
    return None


# Key change is hidden in the app for now: don't spend machine time making keys nobody can pick.
def keys_ready_in_advance():
    return os.environ.get("TUNEWELL_KEYS", "") == "on"
CLICK_VERSION = 4          # same as pipeline/click.py (the web server doesn't load the pipeline)


def job_dir(data_dir, job_id):
    return Path(data_dir) / "jobs" / job_id


def run_render(data_dir, store, kind, job_id, params, commit=_nop, reload=_nop):
    """Worker side: a key change ("pitch") or a mix download ("export") for a finished song."""
    from . import render
    reload()
    key = params["key"]
    try:
        job = store[job_id]
        files = job["report"]["files"]
        out = job_dir(data_dir, job_id) / "out"
        if kind == "warm":                         # one key up and one down, before anyone asks
            _warm_neighbours(data_dir, store, job_id, 0, commit)
            result = {"status": "done"}
            store[key] = {**result, "updated": time.time()}
            return result
        if kind == "pitch":
            made = render.render_pitch(out, files, params["semitones"])
            result = {"status": "done", "urls": {k: f"/files/{job_id}/{v}" for k, v in made.items()},
                      "v": render.PITCH_VERSION}
        elif kind == "click":
            fields = render.remake_click(out, job["report"])
            job = dict(store[job_id])
            job["report"] = {**job["report"], **(fields or {"click_v": -1})}   # -1: nothing to redo
            store[job_id] = job
            result = {"status": "done"}
        elif kind == "voices":
            made = render.render_voices(out, files)
            job = dict(store[job_id])                 # the song now has lead and backing vocals for good
            job["report"] = {**job["report"], "files": {**job["report"]["files"], **made}}
            store[job_id] = job
            # key changes made before the split have no lead/backing: forget them, so the next one
            # adds those two parts in that key (the parts already made are reused, so it's quick)
            for m in range(-6, 7):
                _forget(store, f"{job_id}:pitch:{m:+d}")
            _forget(store, f"{job_id}:warm")
            result = {"status": "done", "urls": {k: f"/files/{job_id}/{v}" for k, v in made.items()}}
        else:
            title = Path(job.get("filename", "song")).stem
            rel = render.render_export(out, files, params["gains"], params["semitones"], params["speed"], title)
            result = {"status": "done", "url": f"/files/{job_id}/{rel}"}
        commit()
    except Exception as e:
        print("render failed", kind, job_id, traceback.format_exc())
        result = {"status": "error", "error": str(e) if isinstance(e, ValueError) else "That didn't work. Try again."}
    store[key] = {**result, "updated": time.time()}
    if kind == "pitch" and result["status"] == "done" and params.get("neighbours", False):
        _warm_neighbours(data_dir, store, job_id, params["semitones"], commit)
    return result


def _current(rec):
    """A finished key change made with today's sound (older ones are made again when next used,
    so every song gets the better voice)."""
    from .render import PITCH_VERSION
    return bool(rec) and rec.get("status") == "done" and rec.get("v") == PITCH_VERSION


def _forget(store, key):
    try:
        del store[key]
    except KeyError:
        pass


def _warm_neighbours(data_dir, store, job_id, n, commit=_nop):
    """After key n, get n+1 and n-1 ready on the same (already warm) machine: people usually step
    the key one at a time, so the next tap plays at once. The person's answer for n went out first."""
    from . import render
    for m in (n + 1, n - 1):
        if m == 0 or not -6 <= m <= 6:
            continue
        key = f"{job_id}:pitch:{m:+d}"
        rec = store.get(key)
        if rec and (_current(rec) or (rec["status"] == "working" and time.time() - rec["updated"] < 15 * 60)):
            continue
        store[key] = {"status": "working", "updated": time.time()}
        try:
            files = store[job_id]["report"]["files"]
            made = render.render_pitch(job_dir(data_dir, job_id) / "out", files, m)
            commit()
            store[key] = {"status": "done", "urls": {k: f"/files/{job_id}/{v}" for k, v in made.items()},
                          "v": render.PITCH_VERSION, "updated": time.time()}
        except Exception:
            print("warming key failed", job_id, m, traceback.format_exc())
            _forget(store, key)


def run_job(data_dir, store, job_id, process_fn, commit=_nop, reload=_nop, on_fail=None):
    """Worker side: process one uploaded song and record the result in `store`."""
    reload()
    job = dict(store[job_id])
    d = job_dir(data_dir, job_id)
    last = [0.0]

    def progress(stage, pct):
        now = time.time()
        if pct in (0, 100) or now - last[0] > 2:
            last[0] = now
            job.update(stage=stage, progress=max(int(pct), int(job.get("progress", 0))), updated=now)
            try:
                store[job_id] = job
            except Exception as e:  # status is cosmetic; never let it break the work
                print("status write failed", repr(e))

    try:
        job.update(status="processing", stage="starting", progress=1, updated=time.time())
        store[job_id] = job
        src = next(d.glob("input.*"))
        report = process_fn(src, d / "out", progress)
        src.unlink(missing_ok=True)  # the uploaded song is no longer needed
        commit()
        job.update(status="done", stage="done", progress=100, report=report)
    except Exception as e:
        print("job failed", job_id, traceback.format_exc())
        job.update(status="error", error=(str(e) if isinstance(e, ValueError)
                   else "Processing failed. Please try another file.") + " This song wasn't counted.")
        if on_fail and not (store.get(job_id) or {}).get("refunded"):   # never give a song back twice
            try:
                on_fail(job)
                job["refunded"] = True
            except Exception:
                print("refund failed", job_id, traceback.format_exc())
    store[job_id] = job
    return job


def cleanup(data_dir, store, max_age_days=7, commit=_nop):
    """Delete results older than their keep time: 7 days, or 30 for songs made on Unlimited."""
    root = Path(data_dir) / "jobs"
    removed = 0
    for d in root.glob("*") if root.exists() else []:
        job = store.get(d.name)
        # a folder with no record yet may be an upload arriving right now: go by its own age
        created = job.get("created", 0) if job else d.stat().st_mtime
        keep = (job or {}).get("keep_days", max_age_days)
        if created >= time.time() - keep * 86400:
            if job and keep > 7:
                store[d.name] = job          # touch it: the job store forgets records idle for 7 days
            continue
        shutil.rmtree(d, ignore_errors=True)
        if job:
            job.update(status="deleted", report=None)
            store[d.name] = job
        removed += 1
    commit()
    return removed


def _minutes(path):
    """Song length in minutes, or None if it can't be read here (the worker checks again)."""
    import subprocess
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True, timeout=20).stdout.strip()
        return float(out) / 60 if out else None
    except Exception:
        return None


def create_app(data_dir, store, spawn, reload=_nop, commit=_nop, site_dir=None, daily_limit=None,
               accounts=None, paystack=None, webhook_secret="", spawn_render=None, link_opener=None):
    data_dir = Path(data_dir)
    daily_limit = int(daily_limit or os.environ.get("DAILY_LIMIT", 20))  # abuse guard per network
    from .accounts import AuthError, public, packs as get_packs

    def bearer(request):
        h = request.headers.get("authorization", "")
        return h[7:].strip() if h.lower().startswith("bearer ") else ""

    def need_user(request):
        user = accounts.user_for(bearer(request)) if accounts else None
        if not user:
            raise HTTPException(401, "Sign in to continue.")
        return user

    def ip_of(request):
        # the last address is the one our own proxy saw; earlier ones can be typed by anyone
        # (skip our cloud's own internal hops, which use private addresses)
        import ipaddress
        fwd = [x.strip() for x in (request.headers.get("x-forwarded-for") or "").split(",") if x.strip()]
        for x in reversed(fwd):
            try:
                if ipaddress.ip_address(x).is_global:
                    return x
            except ValueError:
                continue
        return request.client.host if request.client else "x"
    salt = os.environ.get("STEMLOOP_SALT", "stemloop")
    app = FastAPI(docs_url=None, redoc_url=None)
    from fastapi.middleware.cors import CORSMiddleware
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST", "PATCH"], allow_headers=["*"])

    CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
           "media-src 'self' blob:; font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; "
           "form-action 'self'; frame-ancestors 'none'")
    MAX_UPLOAD = MAX_BYTES + 2 * 1024 * 1024

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # refuse oversized uploads before reading them, so a huge file can't fill the disk
        if request.method == "POST" and request.url.path == "/api/jobs":
            n = request.headers.get("content-length")
            if n is None:
                return JSONResponse({"detail": "Upload the file again."}, status_code=411)
            if not n.isdigit() or int(n) > MAX_UPLOAD:
                return JSONResponse({"detail": "Files must be 50 MB or smaller."}, status_code=413)
        resp = await call_next(request)
        h = resp.headers
        h.setdefault("x-content-type-options", "nosniff")
        h.setdefault("referrer-policy", "strict-origin-when-cross-origin")
        h.setdefault("strict-transport-security", "max-age=31536000; includeSubDomains")
        h.setdefault("permissions-policy", "camera=(), microphone=(), geolocation=(), payment=()")
        h.setdefault("x-frame-options", "DENY")
        if h.get("content-type", "").startswith("text/html"):
            h.setdefault("content-security-policy", CSP)
        return resp

    free_daily = float(os.environ.get("FREE_DAILY_MINUTES", 600))      # cost guard for the free plan, all users
    max_running = int(os.environ.get("MAX_RUNNING_PER_USER", 3))

    def client_key(req: Request):
        ip = ip_of(req)
        day = time.strftime("%Y-%m-%d", time.gmtime())
        return "limit:" + hashlib.sha256(f"{salt}{ip}".encode()).hexdigest()[:24] + ":" + day

    @app.post("/api/jobs")
    async def create_job(request: Request, file: UploadFile = File(...)):
        user = need_user(request)
        name = (file.filename or "song").strip()[:200]
        ext = Path(name).suffix.lower()
        if ext not in ALLOWED:
            raise HTTPException(400, f"Use one of: {', '.join(sorted(ALLOWED))}")
        key = client_key(request)
        used = store.get(key, 0)
        if used >= daily_limit and not accounts.has_paid(user):  # abuse guard for free accounts only
            raise HTTPException(429, f"Daily limit reached ({daily_limit} songs). Try again tomorrow.")

        job_id = uuid.uuid4().hex
        d = job_dir(data_dir, job_id)
        d.mkdir(parents=True, exist_ok=True)
        size = 0
        with open(d / f"input{ext}", "wb") as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_BYTES:
                    f.close()
                    shutil.rmtree(d, ignore_errors=True)
                    raise HTTPException(413, "Files must be 50 MB or smaller.")
                f.write(chunk)
        if size == 0:
            shutil.rmtree(d, ignore_errors=True)
            raise HTTPException(400, "The file is empty.")

        # checking the file and saving the account can take a moment: keep other requests moving
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(start_job, request, user, d, d / f"input{ext}", name, key, used)

    def _digest(path):
        h = hashlib.sha256()
        with open(path, "rb") as f:
            while chunk := f.read(1 << 20):
                h.update(chunk)
        return h.hexdigest()[:32]

    def _same_song(user, digest, free):
        """The person already sent this exact file (on the same plan) and its job is running or done: reuse it."""
        dup_key = f"dup:{user['id']}:{digest}:{'preview' if free else 'full'}"
        prev = store.get(dup_key)
        rec = store.get(prev) if prev else None
        if rec and rec.get("status") in ("queued", "processing", "done") and job_dir(data_dir, prev).exists():
            return dup_key, prev
        return dup_key, None

    def _trim(path, seconds):
        """Keep only the first `seconds` of the song (free plan). Same format, no re-encoding."""
        import subprocess
        tmp = path.with_name("cut" + path.suffix)
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-t", str(seconds), "-c", "copy", str(tmp)],
                           capture_output=True, timeout=60)
        if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:   # some files won't copy-cut: re-encode
            r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-t", str(seconds), str(tmp)],
                               capture_output=True, timeout=120)
        if r.returncode != 0:
            raise HTTPException(400, "That file isn't a song we can read. Use an MP3, WAV or M4A file.")
        tmp.replace(path)

    def _reuse_done(digest, tier, free, job_id, d):
        """Someone already separated this exact file on the same plan: copy their finished parts
        instead of separating it again (same bytes in, same parts out; costs no GPU time)."""
        gkey = f"song:{digest}:{tier}:{'preview' if free else 'full'}"
        prev = store.get(gkey)
        rec = store.get(prev) if prev else None
        src = job_dir(data_dir, prev) / "out" if prev else None
        if not (rec and rec.get("status") == "done" and rec.get("report") and src and src.exists()):
            return gkey, None
        try:
            shutil.copytree(src, d / "out", ignore=shutil.ignore_patterns("pitch", "exports", "*.zip"))
        except Exception:
            print("reuse copy failed", prev, traceback.format_exc())
            shutil.rmtree(d / "out", ignore_errors=True)
            return gkey, None
        files = {k: v for k, v in rec["report"].get("files", {}).items() if (d / "out" / v).exists()}
        return gkey, {**rec["report"], "files": files}

    def start_job(request, user, d, path, name, key, used):
        from .accounts import PREVIEW_SECONDS
        job_id = d.name
        paid = accounts.has_paid(user)
        free = not paid                               # free plan (first song too): the first 2 minutes only
        digest = _digest(path)
        dup_key, prev = _same_song(user, digest, free)
        if prev:                                      # a double tap or a retry: no second job, no second charge
            shutil.rmtree(d, ignore_errors=True)
            return {"jobId": prev, "reused": True}
        minutes = _minutes(path)
        if minutes is None:                           # not audio we can read: refuse before charging
            shutil.rmtree(d, ignore_errors=True)
            raise HTTPException(400, "That file isn't a song we can read. Use an MP3, WAV or M4A file.")
        running = sum(1 for j in user.get("jobs", [])[:20]
                      if (store.get(j) or {}).get("status") in ("queued", "processing")
                      and time.time() - (store.get(j) or {}).get("updated", 0) < 20 * 60)
        if running >= max_running:
            shutil.rmtree(d, ignore_errors=True)
            raise HTTPException(429, f"You have {running} songs being separated. Wait for one to finish.")
        full_minutes = minutes
        if free:
            minutes = min(minutes, PREVIEW_SECONDS / 60)
        why = budget_left(store, free, (accounts.s.get(f"revenue:{time.strftime('%Y-%m', time.gmtime())}", 0) if accounts else 0))
        if why:
            shutil.rmtree(d, ignore_errors=True)
            raise HTTPException(503, why)
        budget_key = "freebudget:" + time.strftime("%Y-%m-%d", time.gmtime())
        if not paid and store.get(budget_key, 0) >= free_daily:
            shutil.rmtree(d, ignore_errors=True)
            raise HTTPException(503, "Free separations are full for today. Try again tomorrow, or go Unlimited.")
        try:
            paid_with = accounts.charge_song(user, full_minutes)
        except AuthError as e:
            shutil.rmtree(d, ignore_errors=True)
            raise HTTPException(e.status, str(e))
        if free and full_minutes * 60 > PREVIEW_SECONDS + 1:
            _trim(path, PREVIEW_SECONDS)             # free: the first 2 minutes only
        accounts.add_jobs(user, job_id)
        store[key] = used + 1
        if not paid:
            store[budget_key] = store.get(budget_key, 0) + minutes
        tier = "basic" if str(paid_with).startswith("free:") else "full"
        store[job_id] = {"status": "queued", "stage": "starting", "progress": 1,
                         "filename": name, "created": time.time(), "updated": time.time(),
                         "uid": user["id"], "paid_with": paid_with,
                         # the first song and Unlimited get everything; free minutes get vocals and the rest
                         "tier": tier,
                         "keep_days": 30 if paid_with in ("pass", "credit") else 7}
        if free and full_minutes * 60 > PREVIEW_SECONDS + 1:
            store[job_id]["preview"] = {"seconds": PREVIEW_SECONDS, "full_minutes": round(full_minutes, 2)}
        gkey, report = _reuse_done(digest, tier, free, job_id, d)
        if report:                                    # separated before: ready at once, no GPU time
            for p in d.glob("input.*"):
                p.unlink(missing_ok=True)
            store[job_id] = {**store[job_id], "status": "done", "stage": "done", "progress": 100,
                             "report": report, "reused_from": store.get(gkey), "updated": time.time()}
            commit()
            store[dup_key] = job_id
            return {"jobId": job_id}
        spend(store, COST["song_base"] + COST["song_per_min"] * minutes, free)
        commit()
        try:
            spawn(job_id)
        except Exception:
            store[job_id] = {**store[job_id], "status": "error", "refunded": True,
                             "error": "The processing server is unavailable. Try again shortly."}
            accounts.refund_song(user["id"], paid_with)
            raise HTTPException(502, "The processing server is unavailable.")
        store[dup_key] = job_id
        store[gkey] = job_id                          # the next identical upload can reuse these parts
        return {"jobId": job_id}

    @app.post("/api/jobs/link")
    def create_job_from_link(request: Request, body: dict = Body(...)):
        """Add a song from a share link: our server downloads it, the phone sends nothing."""
        from .fetchlink import LinkError, fetch
        user = need_user(request)
        if not accounts.has_paid(user):
            raise HTTPException(402, "Adding songs from a link is part of Unlimited.")
        url = str((body or {}).get("url") or "").strip()
        if not url or len(url) > 2000:
            raise HTTPException(400, "Paste a link to a song file.")
        key = client_key(request)
        used = store.get(key, 0)
        if used >= daily_limit and not accounts.has_paid(user):
            raise HTTPException(429, f"Daily limit reached ({daily_limit} songs). Try again tomorrow.")
        job_id = uuid.uuid4().hex
        d = job_dir(data_dir, job_id)
        d.mkdir(parents=True, exist_ok=True)
        try:
            path, name = fetch(url, str(d / "input"), ALLOWED, MAX_BYTES, opener=link_opener)
        except LinkError as e:
            shutil.rmtree(d, ignore_errors=True)
            raise HTTPException(400, str(e))
        if _minutes(path) is None:
            shutil.rmtree(d, ignore_errors=True)
            raise HTTPException(400, "That file isn't a song we can read.")
        return start_job(request, user, d, Path(path), name, key, used)

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str):
        if not UUID_RE.match(job_id):
            raise HTTPException(400, "Bad job id.")
        job = store.get(job_id)
        if not job:
            raise HTTPException(404, "Job not found.")
        # watchdog: a job whose worker went silent for 20 minutes has died (e.g. a restart)
        if job.get("status") in ("queued", "processing") and time.time() - job.get("updated", job.get("created", time.time())) > 20 * 60:
            job = {**job, "status": "error",
                   "error": "Processing stopped unexpectedly. This song wasn't counted: please upload it again."}
            if accounts and job.get("uid") and not job.get("refunded"):
                try:          # the machine died (crash, out of memory, time limit): give the song back once
                    accounts.refund_song(job["uid"], job.get("paid_with"))
                    job["refunded"] = True
                except Exception:
                    print("refund failed", job_id, traceback.format_exc())
            store[job_id] = job
        out = {k: job.get(k) for k in ("status", "stage", "progress", "error", "report", "filename", "keep_days", "preview")}
        urls = {}
        if job.get("status") == "done" and job.get("report"):
            for k, p in job["report"].get("files", {}).items():
                urls[k] = f"/files/{job_id}/{p}?v=1"
            if job.get("tier") != "basic":
                urls["all_zip"] = f"/files/{job_id}/all.zip"
        out["urls"] = urls
        return JSONResponse(out, headers={"cache-control": "no-store"})

    def need_full(job, what):
        if job.get("tier") == "basic" or (job.get("report") or {}).get("tier") == "basic":
            raise HTTPException(402, f"{what} is part of Unlimited. Go Unlimited to use it on your songs.")

    @app.get("/files/{job_id}/all.zip")
    def get_zip(job_id: str, download: str | None = None, format: str = "mp3"):
        """Every part in one zip, ready for a DAW: MP3 320k or lossless 24-bit FLAC, plus a tempo map,
        the chords as MIDI and a chord chart (letters and Nashville numbers)."""
        import tempfile, zipfile
        from starlette.background import BackgroundTask
        from pipeline import midi
        if not UUID_RE.match(job_id):
            raise HTTPException(400, "Bad job id.")
        job = store.get(job_id) or {}
        rep = job.get("report") or {}
        files = rep.get("files") or {}
        if job.get("status") != "done" or not files:
            raise HTTPException(404, "Not found.")
        need_full(job, "Downloading every part")
        lossless = format == "flac"
        base = job_dir(data_dir, job_id) / "out"
        title = re.sub(r'[\\/:*?"<>|]', "", Path(job.get("filename", "song")).stem)[:100] or "song"
        has_extra = "stem_guitar_mp3" in files or "stem_piano_mp3" in files
        names = {"vocals": "Vocals", "lead": "Lead vocals", "backing": "Backing vocals", "instrumental": "Instrumental",
                 "drums": "Drums", "bass": "Bass", "guitar": "Guitar",
                 "piano": "Piano and keys", "other": "Other instruments" if has_extra else "Keys and other"}
        bpm, key, meter = rep.get("bpm") or 0, rep.get("key") or "", int(rep.get("meter") or 4)
        tag = " - ".join(x for x in (f"{round(bpm)} BPM" if bpm else "", key) if x)
        tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
            def add(k, label, ext):
                f = base / files[k] if k in files else None
                if f is not None and not f.is_file():
                    reload()
                if f is not None and f.is_file():
                    z.write(f, f"{title} - {label}{f' ({tag})' if tag else ''}.{ext}")
            for part, label in names.items():
                add(f"stem_{part}" if lossless else f"stem_{part}_mp3", label, "flac" if lossless else "mp3")
            add("click_song" if lossless else "click_song_mp3", "Metronome", "flac" if lossless else "mp3")
            beats, downbeats, chords = rep.get("beats") or [], rep.get("downbeats") or [], rep.get("chords") or []
            tm = midi.tempo_map(beats, downbeats, meter)
            if tm:
                z.writestr(f"{title} - Tempo map.mid", tm)
            cm = midi.chords_midi(chords, beats, downbeats, meter)
            if cm:
                z.writestr(f"{title} - Chords.mid", cm)
            for nums, label in ((False, "Chord chart"), (True, "Chord chart (Nashville numbers)")):
                chart = midi.chord_chart(title, key, bpm, meter, beats, downbeats, chords, rep.get("sections"), nums)
                if chart:
                    z.writestr(f"{title} - {label}.txt", chart)
            z.writestr("Read me.txt", f"{title}\n\nPlace every audio file and both MIDI files at the very start of your session (bar 1, "
                       "time 0). The tempo map follows the song's real beats, so your bar lines line up with the music.\n"
                       "Audio: " + ("24-bit FLAC, 44.1 kHz." if lossless else "MP3, 320 kbps.") + "\n\nMade with Tunewell.\n")
        tmp.close()
        return FileResponse(tmp.name, media_type="application/zip",
                            filename=f"{title} - {'studio pack' if lossless else 'stems'}.zip",
                            background=BackgroundTask(lambda: os.unlink(tmp.name)))

    @app.get("/files/{job_id}/{path:path}")
    def get_file(job_id: str, path: str, download: str | None = None):
        if not UUID_RE.match(job_id):
            raise HTTPException(400, "Bad job id.")
        base = (job_dir(data_dir, job_id) / "out").resolve()
        target = (base / path).resolve()
        if base not in target.parents:
            raise HTTPException(404, "Not found.")
        if not target.is_file():
            reload()
        if not target.is_file():
            raise HTTPException(404, "Not found.")
        kw = {}
        if download:
            kw["filename"] = re.sub(r'[\\/:*?"<>|]', "", download)[:150] or target.name
        # a song's files never change once made (a new key or mix gets a new name), so phones keep them;
        # "private": only the person's own phone may keep a copy, never a shared cache or CDN
        return FileResponse(target, headers={"cache-control": "private, max-age=604800, immutable"}, **kw)

    # ------------------------------------------------------------ key change and mix download
    from . import render as R

    def done_job(job_id):
        if not UUID_RE.match(job_id):
            raise HTTPException(400, "Bad job id.")
        job = store.get(job_id)
        if not job or job.get("status") != "done" or not job.get("report"):
            raise HTTPException(404, "That song isn't ready.")
        return job

    def task(key, kind, job_id, params):
        """Start a render unless it's done or already running; return its record."""
        rec = store.get(key)
        done = _current(rec) if kind == "pitch" else bool(rec) and rec["status"] == "done"
        if rec and (done or (rec["status"] == "working" and time.time() - rec["updated"] < 15 * 60)):
            return rec
        rec = {"status": "working", "updated": time.time()}
        store[key] = rec
        job = store.get(job_id) or {}
        paid_song = job.get("paid_with") in ("pass", "credit")
        if kind == "pitch":
            params = {**params, "neighbours": paid_song}   # keys one up and down ready in advance: Unlimited only
        mins = float((job.get("report") or {}).get("duration_seconds", 240)) / 60
        spend(store, {"pitch": COST["pitch"] * (3 if paid_song else 1), "warm": COST["warm"],
                      "voices": COST["voices_per_min"] * mins}.get(kind, COST["export"]), not paid_song)
        try:
            (spawn_render or (lambda *a: None))(kind, job_id, {**params, "key": key})
        except Exception:
            rec = {"status": "error", "error": "The audio server is busy. Try again shortly.", "updated": time.time()}
            store[key] = rec
        return store.get(key) or rec

    def public_task(rec):
        return {k: v for k, v in rec.items() if k not in ("updated", "v")}

    @app.post("/api/jobs/{job_id}/pitch")
    def pitch_start(job_id: str, body: dict, request: Request):
        user = need_user(request)
        need_full(done_job(job_id), "Changing the key")
        try:
            n = R.check_semitones(body.get("semitones", 0))
        except (TypeError, ValueError) as e:
            raise HTTPException(400, str(e) if isinstance(e, ValueError) else "Bad key change.")
        if n == 0:
            return {"status": "done", "urls": {}}
        key = f"{job_id}:pitch:{n:+d}"
        if not store.get(key):  # fair use on new key changes
            day = f"pitches:{user['id']}:{time.strftime('%Y-%m-%d', time.gmtime())}"
            if store.get(day, 0) >= 80:
                raise HTTPException(429, "You've made 80 key changes today. Try again tomorrow.")
            store[day] = store.get(day, 0) + 1
        return public_task(task(key, "pitch", job_id, {"semitones": n}))

    @app.post("/api/jobs/{job_id}/warm")
    def warm_keys(job_id: str, request: Request):
        """Called when a song opens: get one key up and one key down ready, so the first key change
        plays at once. Quiet: never an error for the person, never counted as a key change."""
        user = need_user(request)
        job = done_job(job_id)
        rep = job.get("report") or {}
        extra = {}
        cv = rep.get("click_v", 0)
        if cv != -1 and cv < CLICK_VERSION and "click_song_play" in (rep.get("files") or {}):
            # made before the better metronome: redo its click from its drums (CPU, seconds); the
            # app checks back and swaps the new click in
            if task(f"{job_id}:click", "click", job_id, {}).get("status") != "error":
                extra = {"click": "redoing", "click_v": CLICK_VERSION}
        if not keys_ready_in_advance() or job.get("paid_with") not in ("pass", "credit"):
            return {"status": "skipped", **extra}          # keys ready in advance: Unlimited songs only
        if all(_current(store.get(f"{job_id}:pitch:{m:+d}")) for m in (1, -1)):
            return {"status": "done", **extra}
        day = f"warms:{user['id']}:{time.strftime('%Y-%m-%d', time.gmtime())}"
        if store.get(day, 0) >= 60:
            return {"status": "skipped", **extra}
        store[day] = store.get(day, 0) + 1
        return {**public_task(task(f"{job_id}:warm", "warm", job_id, {})), **extra}

    @app.get("/api/jobs/{job_id}/pitch/{n}")
    def pitch_status(job_id: str, n: int):
        rec = store.get(f"{job_id}:pitch:{n:+d}")
        if not rec:
            raise HTTPException(404, "Not started.")
        return JSONResponse(public_task(rec), headers={"cache-control": "no-store"})

    @app.post("/api/jobs/{job_id}/voices")
    def voices_start(job_id: str, request: Request):
        """Split the vocals into lead and backing vocals (Unlimited)."""
        user = need_user(request)
        job = done_job(job_id)
        need_full(job, "Splitting lead and backing vocals")
        files = (job.get("report") or {}).get("files") or {}
        if "stem_lead_play" in files:
            return {"status": "done", "urls": {k: f"/files/{job_id}/{v}" for k, v in files.items()
                                               if k.startswith(("stem_lead", "stem_backing"))}}
        if not ("stem_vocals" in files or "stem_vocals_mp3" in files):
            raise HTTPException(400, "This song has no vocals to split.")
        key = f"{job_id}:voices"
        if not store.get(key):
            day = f"voices:{user['id']}:{time.strftime('%Y-%m-%d', time.gmtime())}"
            if store.get(day, 0) >= 20:
                raise HTTPException(429, "You've split 20 songs' vocals today. Try again tomorrow.")
            store[day] = store.get(day, 0) + 1
        return public_task(task(key, "voices", job_id, {}))

    @app.get("/api/jobs/{job_id}/voices")
    def voices_status(job_id: str):
        done_job(job_id)
        t = store.get(f"{job_id}:voices")
        if not t:
            raise HTTPException(404, "Not started.")
        return public_task(t)

    @app.post("/api/jobs/{job_id}/export")
    def export_start(job_id: str, body: dict, request: Request):
        user = need_user(request)
        need_full(done_job(job_id), "Exporting your mix")
        try:
            gains, n, speed = R.check_export(body.get("gains"), body.get("semitones", 0), body.get("speed", 1))
        except (TypeError, ValueError) as e:
            raise HTTPException(400, str(e) if isinstance(e, ValueError) else "Bad mix settings.")
        eid = R.export_id(gains, n, speed)
        key = f"{job_id}:export:{eid}"
        if not store.get(key):  # a fair-use guard on new exports only
            day = f"exports:{user['id']}:{time.strftime('%Y-%m-%d', time.gmtime())}"
            used = store.get(day, 0)
            if used >= 60:
                raise HTTPException(429, "You've made 60 downloads today. Try again tomorrow.")
            store[day] = used + 1
        rec = task(key, "export", job_id, {"gains": gains, "semitones": n, "speed": speed})
        return {**public_task(rec), "id": eid}

    @app.get("/api/jobs/{job_id}/export/{eid}")
    def export_status(job_id: str, eid: str):
        if not re.match(r"^[0-9a-f]{16}$", eid):
            raise HTTPException(400, "Bad id.")
        rec = store.get(f"{job_id}:export:{eid}")
        if not rec:
            raise HTTPException(404, "Not started.")
        return JSONResponse({**public_task(rec), "id": eid}, headers={"cache-control": "no-store"})

    # ------------------------------------------------------------ accounts
    def auth_call(fn):
        try:
            return fn()
        except AuthError as e:
            raise HTTPException(e.status, str(e))

    @app.post("/api/auth/signup")
    def signup(body: dict, request: Request):
        lim = "signups:" + hashlib.sha256(f"{salt}{ip_of(request)}".encode()).hexdigest()[:24] + ":" + time.strftime("%Y-%m-%d", time.gmtime())
        if store.get(lim, 0) >= int(os.environ.get("SIGNUPS_PER_NETWORK", 5)):
            raise HTTPException(429, "Too many new accounts from this network today. Try again tomorrow.")
        tok, me = auth_call(lambda: accounts.signup(body.get("name"), body.get("email"), body.get("password")))
        store[lim] = store.get(lim, 0) + 1
        return {"token": tok, "me": me}

    @app.post("/api/auth/login")
    def login(body: dict, request: Request):
        tok, me = auth_call(lambda: accounts.login(body.get("email"), body.get("password"), ip_of(request)))
        return {"token": tok, "me": me}

    @app.post("/api/auth/logout")
    def logout(request: Request):
        accounts.logout(bearer(request))
        return {"ok": True}

    # ------------------------------------------------------------ forgotten password, account deletion
    from . import mailer

    def inbox():
        """Where contact messages go: the SUPPORT_EMAIL secret. Server side only, never shown on the site."""
        v = os.environ.get("SUPPORT_EMAIL", "").strip()
        return "" if v in ("", "none") else v

    @app.get("/api/info")
    def info():
        """What the app needs before anyone signs in: prices, how to reset a password, who to contact."""
        return JSONResponse({"packs": get_packs(), "reset_by_email": mailer.enabled()},
                            headers={"cache-control": "no-store"})

    @app.post("/api/auth/forgot")
    def forgot(body: dict, request: Request):
        if not mailer.enabled():
            raise HTTPException(503, "Send us a message from the Contact page with your account's email, and we'll help you back in.")
        day = time.strftime("%Y-%m-%d", time.gmtime())
        lim = "forgot:" + hashlib.sha256(f"{salt}{ip_of(request)}".encode()).hexdigest()[:24] + ":" + day
        email = str(body.get("email") or "").strip().lower()[:200]
        elim = "forgot:" + hashlib.sha256(f"{salt}{email}".encode()).hexdigest()[:24] + ":" + day
        if store.get(lim, 0) >= 10 or store.get(elim, 0) >= 3:
            raise HTTPException(429, "Too many reset emails today. Try again tomorrow.")
        store[lim], store[elim] = store.get(lim, 0) + 1, store.get(elim, 0) + 1
        tok = accounts.start_reset(email)
        if tok:
            host = request.url.netloc
            local = host.split(":")[0] in ("localhost", "127.0.0.1", "testserver")
            link = f"{'http' if local else 'https'}://{host}/reset?token={tok}"
            user = accounts.s.get(f"user:{email}") or {}
            text, html = mailer.reset_email(user.get("name", "there"), link)
            try:
                mailer.send(email, "Reset your Tunewell password", text, html)
            except Exception as e:
                print("reset email failed:", type(e).__name__)
        # the same answer whether or not the email has an account
        return {"ok": True, "message": "If that email has a Tunewell account, a reset link is on its way. Check your inbox and spam."}

    @app.post("/api/contact")
    def contact(body: dict, request: Request):
        """A message from the Contact page. Kept, then sent to the inbox; the address is never shown."""
        if str(body.get("website") or "").strip():          # a field people can't see: only robots fill it in
            return {"ok": True}
        name = str(body.get("name") or "").strip()[:80]
        email = str(body.get("email") or "").strip().lower()[:200]
        topic = str(body.get("topic") or "Other").strip()[:40]
        text = str(body.get("message") or "").strip()[:4000]
        if not name:
            raise HTTPException(400, "Enter your name.")
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            raise HTTPException(400, "Enter a valid email address, so we can reply.")
        if len(text) < 5:
            raise HTTPException(400, "Write your message.")
        day = time.strftime("%Y-%m-%d", time.gmtime())
        lim = "contact:" + hashlib.sha256(f"{salt}{ip_of(request)}".encode()).hexdigest()[:24] + ":" + day
        if store.get(lim, 0) >= 5:
            raise HTTPException(429, "You've sent 5 messages today. We'll reply to those first.")
        store[lim] = store.get(lim, 0) + 1
        user = accounts.user_for(bearer(request)) if accounts else None
        msg = {"name": name, "email": email, "topic": topic, "message": text, "at": time.time(),
               "account": (user or {}).get("email"), "sent": False}
        key = f"msg:{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}-{uuid.uuid4().hex[:6]}"
        to = inbox()
        if to:
            try:
                msg["sent"] = mailer.forward(to, msg)
            except Exception as e:
                print("contact message not sent:", type(e).__name__)
        if accounts:
            accounts.s[key] = msg                              # kept even if sending failed
        return {"ok": True}

    @app.post("/api/auth/reset")
    def reset(body: dict):
        tok, me = auth_call(lambda: accounts.finish_reset(body.get("token"), body.get("password")))
        return {"token": tok, "me": me}

    @app.post("/api/me/delete")
    def delete_me(body: dict, request: Request):
        user = need_user(request)
        job_ids = auth_call(lambda: accounts.delete_account(user, body.get("password")))
        for jid in job_ids:                          # their songs go too
            if UUID_RE.match(jid):
                shutil.rmtree(job_dir(data_dir, jid), ignore_errors=True)
                j = store.get(jid)
                if j:
                    j.update(status="deleted", report=None, uid=None)
                    store[jid] = j
        commit()
        accounts.logout(bearer(request))
        return {"ok": True}

    @app.get("/api/me")
    def me(request: Request):
        user = need_user(request)
        return JSONResponse({"me": public(user), "packs": get_packs(), "payments": bool(paystack and paystack.enabled)},
                            headers={"cache-control": "no-store"})

    @app.patch("/api/me")
    def update_me(body: dict, request: Request):
        user = need_user(request)
        return {"me": public(auth_call(lambda: accounts.set_name(user, body.get("name"))))}

    @app.post("/api/me/password")
    def change_password(body: dict, request: Request):
        user = need_user(request)
        tok = auth_call(lambda: accounts.change_password(user, body.get("current"), body.get("new")))
        return {"ok": True, "token": tok}

    @app.get("/api/my/jobs")
    def my_jobs(request: Request):
        user = need_user(request)
        items = []
        for jid in user.get("jobs", [])[:50]:
            j = store.get(jid)
            if not j or j.get("status") == "deleted":
                continue
            r = j.get("report") or {}
            items.append({"id": jid, "title": Path(j.get("filename", "song")).stem, "status": j.get("status"),
                          "progress": j.get("progress", 0), "bpm": r.get("bpm"), "created": j.get("created")})
        return JSONResponse({"jobs": items}, headers={"cache-control": "no-store"})

    # ------------------------------------------------------------ payments
    @app.post("/api/pay/start")
    def pay_start(body: dict, request: Request):
        user = need_user(request)
        if not (paystack and paystack.enabled):
            raise HTTPException(503, "Payments aren't switched on yet.")
        base = str(body.get("return_url") or "").strip()
        from urllib.parse import urlparse
        host = request.url.netloc
        local = host.split(":")[0] in ("localhost", "127.0.0.1", "testserver")
        u = urlparse(base)
        same_site = u.netloc == host and (u.scheme == "https" or local)
        if not (same_site or base.startswith(("tunewell://", "dwomsua://", "stemloop://", "exp://"))):
            base = f"{'http' if local else 'https'}://{host}/paid"   # never send people back to someone else's site
        return auth_call(lambda: accounts.start_payment(user, body.get("pack"), base, paystack))

    @app.get("/api/pay/confirm/{reference}")
    def pay_confirm(reference: str, request: Request):
        user = need_user(request)
        rec = auth_call(lambda: accounts.confirm_payment(reference, paystack))
        if rec["uid"] != user["id"]:
            raise HTTPException(404, "Unknown payment.")
        fresh = accounts.user_for(bearer(request))
        return {"status": rec["status"], "songs": rec["pack"].get("songs"), "pass": rec["pack"].get("kind") == "pass", "me": public(fresh)}

    @app.post("/api/pay/webhook")
    async def pay_webhook(request: Request):
        raw = await request.body()
        if not (paystack and paystack.signature_ok(raw, {k.lower(): v for k, v in request.headers.items()}, webhook_secret)):
            raise HTTPException(401, "bad signature")
        try:
            ev = __import__("json").loads(raw)
            if ev.get("event") == "charge.success":
                ref = (ev.get("data") or {}).get("reference", "")
                if ref.startswith("sl_"):
                    accounts.confirm_payment(ref, paystack)  # re-checks with Paystack itself
        except Exception:
            print("webhook handling failed", traceback.format_exc())
        return {"ok": True}

    @app.get("/api/health")
    def health():
        key = getattr(paystack, "key", "") or ""
        mode = "live" if key.startswith("sk_live") else "test" if key.startswith("sk_test") else "off"
        return {"ok": True, "payments": mode, "email": mailer.enabled()}

    if site_dir and Path(site_dir).is_dir():
        site = Path(site_dir).resolve()

        import gzip as _gzip
        from fastapi.responses import Response
        packed = {}  # path -> gzip bytes, made once per container
        TEXT = {".js": "application/javascript", ".css": "text/css", ".html": "text/html; charset=utf-8",
                ".json": "application/json", ".svg": "image/svg+xml", ".ttf": "font/ttf", ".map": "application/json"}

        def send(target, request, cache):
            kind = TEXT.get(target.suffix)
            if kind and "gzip" in request.headers.get("accept-encoding", ""):
                if target not in packed:
                    packed[target] = _gzip.compress(target.read_bytes(), 6)
                return Response(packed[target], media_type=kind,
                                headers={"content-encoding": "gzip", "vary": "accept-encoding", "cache-control": cache})
            return FileResponse(target, headers={"cache-control": cache})

        @app.get("/{path:path}")
        def site_file(path: str, request: Request):
            # the app is a single page: real files are served, every other path gets index.html
            target = (site / path).resolve()
            if path and site in target.parents and target.is_file():
                # files with a content hash in their name never change: keep them a year
                hashed = path.startswith("_expo/static/") or path.startswith("assets/")
                return send(target, request, "public, max-age=31536000, immutable" if hashed else "public, max-age=3600")
            return send(site / "index.html", request, "no-cache")
    return app
