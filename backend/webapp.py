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
import os
import re
import shutil
import time
import traceback
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

ALLOWED = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus"}
MAX_BYTES = 50 * 1024 * 1024
UUID_RE = re.compile(r"^[0-9a-f]{32}$")


def _nop():
    pass


def job_dir(data_dir, job_id):
    return Path(data_dir) / "jobs" / job_id


def run_job(data_dir, store, job_id, process_fn, commit=_nop, reload=_nop):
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
        job.update(status="error", error=str(e) if isinstance(e, ValueError)
                   else "Processing failed. Please try another file.")
    store[job_id] = job
    return job


def cleanup(data_dir, store, max_age_days=7, commit=_nop):
    """Delete results older than max_age_days."""
    root = Path(data_dir) / "jobs"
    cutoff = time.time() - max_age_days * 86400
    removed = 0
    for d in root.glob("*") if root.exists() else []:
        job = store.get(d.name)
        created = job.get("created", 0) if job else 0
        if created < cutoff:
            shutil.rmtree(d, ignore_errors=True)
            if job:
                job.update(status="deleted", report=None)
                store[d.name] = job
            removed += 1
    commit()
    return removed


def create_app(data_dir, store, spawn, reload=_nop, commit=_nop, site_dir=None, daily_limit=None):
    data_dir = Path(data_dir)
    daily_limit = int(daily_limit or os.environ.get("DAILY_LIMIT", 5))
    salt = os.environ.get("STEMLOOP_SALT", "stemloop")
    app = FastAPI(docs_url=None, redoc_url=None)
    from fastapi.middleware.cors import CORSMiddleware
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"])

    def client_key(req: Request):
        ip = (req.headers.get("x-forwarded-for") or "").split(",")[0].strip() or (req.client.host if req.client else "x")
        day = time.strftime("%Y-%m-%d", time.gmtime())
        return "limit:" + hashlib.sha256(f"{salt}{ip}".encode()).hexdigest()[:24] + ":" + day

    @app.post("/api/jobs")
    async def create_job(request: Request, file: UploadFile = File(...)):
        name = (file.filename or "song").strip()[:200]
        ext = Path(name).suffix.lower()
        if ext not in ALLOWED:
            raise HTTPException(400, f"Use one of: {', '.join(sorted(ALLOWED))}")
        key = client_key(request)
        used = store.get(key, 0)
        if used >= daily_limit:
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

        store[key] = used + 1
        store[job_id] = {"status": "queued", "stage": "waiting for a GPU", "progress": 0,
                         "filename": name, "created": time.time(), "updated": time.time()}
        commit()
        try:
            spawn(job_id)
        except Exception:
            store[job_id] = {**store[job_id], "status": "error",
                             "error": "The processing server is unavailable. Try again shortly."}
            raise HTTPException(502, "The processing server is unavailable.")
        return {"jobId": job_id}

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str):
        if not UUID_RE.match(job_id):
            raise HTTPException(400, "Bad job id.")
        job = store.get(job_id)
        if not job:
            raise HTTPException(404, "Job not found.")
        # watchdog: a job whose worker went silent for 20 minutes has died (e.g. a restart)
        if job.get("status") in ("queued", "processing") and time.time() - job.get("updated", job.get("created", time.time())) > 20 * 60:
            job = {**job, "status": "error", "error": "Processing stopped unexpectedly. Please upload the song again."}
            store[job_id] = job
        out = {k: job.get(k) for k in ("status", "stage", "progress", "error", "report", "filename")}
        urls = {}
        if job.get("status") == "done" and job.get("report"):
            for k, p in job["report"].get("files", {}).items():
                urls[k] = f"/files/{job_id}/{p}?v=1"
        out["urls"] = urls
        return JSONResponse(out, headers={"cache-control": "no-store"})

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
        return FileResponse(target, **kw)

    @app.get("/api/health")
    def health():
        return {"ok": True}

    if site_dir and Path(site_dir).is_dir():
        site = Path(site_dir).resolve()

        @app.get("/{path:path}")
        def site_file(path: str):
            # the app is a single page: real files are served, every other path gets index.html
            target = (site / path).resolve()
            if path and site in target.parents and target.is_file():
                return FileResponse(target)
            return FileResponse(site / "index.html", headers={"cache-control": "no-cache"})
    return app
