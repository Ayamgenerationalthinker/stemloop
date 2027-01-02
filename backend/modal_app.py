"""StemLoop on Modal: website, uploads, GPU processing and downloads in one app.

Deploy:  modal deploy backend/modal_app.py      (or let the GitHub Action do it)
Modal prints the site address, e.g. https://<workspace>--stemloop-web.modal.run

Storage: a Modal Volume ("stemloop-data") holds uploads and results.
Job status: a Modal Dict ("stemloop-jobs").
Results are deleted after 7 days by a daily cleanup.
"""
import os
from pathlib import Path

import modal

# GPU type comes from the deploy environment (GitHub repo variable STEMLOOP_GPU, e.g. "L4").
# Empty = run on CPUs: no card needed on Modal, slower (about 2x the song length), no RoFormer.
GPU = os.environ.get("STEMLOOP_GPU", "").strip() or None
QUALITY = "high" if GPU else "fast"

ROOT = Path(__file__).resolve().parent.parent
DATA = "/data"
RENDER_CPUS = int(os.environ.get("STEMLOOP_RENDER_CPUS") or 32)  # processors for a key change
SITE = "/site"
MODEL_DIR = "/models"


def download_models():
    """Bake all model weights into the image so a job starts fast."""
    from demucs.pretrained import get_model
    get_model("htdemucs_ft")
    get_model("htdemucs")          # the quick model for free-plan songs
    get_model("htdemucs_6s")
    from audio_separator.separator import Separator
    Separator(model_file_dir=MODEL_DIR).load_model(model_filename="model_bs_roformer_ep_317_sdr_12.9755.ckpt")
    # lead and backing vocals (same name as backend/render.py KARAOKE_MODEL)
    Separator(model_file_dir=MODEL_DIR).load_model(model_filename="mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt")
    from beat_this.inference import File2Beats
    File2Beats(checkpoint_path="final0", device="cpu", dbn=False)


gpu_image = (
    modal.Image.debian_slim(python_version="3.13")
    .apt_install("ffmpeg", "rubberband-cli")
    .run_commands("rubberband --version")  # key changes: Rubber Band's R3 engine (natural voices)
    .pip_install(
        "torch", "torchaudio", "demucs==4.1.0", "librosa==1.1.0", "soundfile", "scipy", "numpy",
        "tqdm", "einops", "soxr", "rotary-embedding-torch", "beat-this", "audio-separator[gpu]",
        "audioread", "standard-aifc", "standard-sunau",
        "fastapi[standard]",
    )
    .env({"STEMLOOP_MODEL_DIR": MODEL_DIR})
    .run_function(download_models)
    .add_local_python_source("pipeline", "backend")
)

web_image = (
    modal.Image.debian_slim(python_version="3.13")
    .apt_install("ffmpeg")  # ffprobe: song length at upload
    .pip_install("fastapi[standard]", "numpy")
    .add_local_dir(str(ROOT / "app" / "dist"), SITE)
    .add_local_python_source("backend")
)

# Key changes and mix downloads: no AI models, so the machine starts in seconds
render_image = (
    modal.Image.debian_slim(python_version="3.13")
    .apt_install("ffmpeg", "rubberband-cli")
    .run_commands("rubberband --version")
    .pip_install("numpy", "soundfile", "fastapi[standard]",
                 "librosa==1.1.0", "scipy", "soxr")    # songs made before the better metronome get a new click here
    .env({"STEMLOOP_RENDER_CPUS": str(RENDER_CPUS)})
    .add_local_python_source("pipeline", "backend")
)

app = modal.App("stemloop")
volume = modal.Volume.from_name("stemloop-data", create_if_missing=True)
jobs = modal.Dict.from_name("stemloop-jobs", create_if_missing=True)
users = modal.Dict.from_name("stemloop-accounts", create_if_missing=True)
PIECES_MAX = int(os.environ.get("STEMLOOP_PIECES_MAX") or 12)     # machines at once for one song (cost)


def account_store():
    """Accounts, payments and sessions: the Dict for speed, files on the volume so nothing expires."""
    from backend.durable import DurableStore
    return DurableStore(users, f"{DATA}/accounts", commit=volume.commit, reload=volume.reload)
# Paystack keys come from GitHub secrets via the deploy workflow ("none" = payments off)
secrets = [modal.Secret.from_name("stemloop-secrets")]


def _paystack():
    import os
    from backend.accounts import Paystack
    key = os.environ.get("PAYSTACK_SECRET_KEY", "")
    return Paystack("" if key in ("", "none") else key)


# Without a GPU this machine only coordinates: the heavy separation runs on the piece machines,
# so it stays small (Modal bills what a machine reserves, even while it waits).
# With a GPU, this machine separates the song itself, then analyses and saves the parts on its own cores.
# Modal bills the larger of what a machine reserves and what it uses, also while it waits idle, so each
# machine reserves little and may grow up to its limit only while it is working.
@app.function(image=gpu_image, gpu=GPU, secrets=secrets, cpu=(2.0, 8.0) if GPU else 2.0,
              memory=(8192, 16384) if GPU else 12288,
              timeout=(20 if GPU else 90) * 60, volumes={DATA: volume}, max_containers=8,
              scaledown_window=60)   # awake 1 min after a song, then off: nothing is billed while no one uses it
def process_job(job_id: str):
    from backend.webapp import run_job
    from pipeline.process import process
    quality = "basic" if (jobs.get(job_id) or {}).get("tier") == "basic" else QUALITY

    def process_fn(src, out_dir, progress):
        stems = None
        if not GPU:
            try:
                stems = parallel_separate(job_id, src, progress, quality)
            except Exception:  # never lose a song to the fast path: one big machine does it all
                import traceback
                print("parallel separation failed, using one machine", traceback.format_exc())
                progress("separating", 8)
                separate_whole.remote(job_id, str(src), quality)
                stems = _load_pieces(src, [(0, None)])[0][2]
                if quality == "basic":
                    stems["_basic"] = True
                else:
                    from pipeline.separate import merge_small_parts
                    stems = merge_small_parts(stems)
        rep = process(src, out_dir, stems=stems, quality=quality, progress=progress)
        # songs with every part get lead and backing vocals in the same job: on the GPU it's a few
        # seconds more here, instead of a second machine starting later when someone taps "Split"
        if GPU and quality != "basic" and "stem_vocals" in rep.get("files", {}):
            try:
                from backend import render
                progress("splitting lead and backing vocals", 96)
                rep["files"].update(render.render_voices(Path(out_dir), rep["files"]))
            except Exception:
                import traceback
                print("lead/backing split failed; the Split button stays", traceback.format_exc())
        return rep

    from backend.accounts import Accounts
    refund = lambda job: Accounts(account_store()).refund_song(job["uid"], job["paid_with"]) if job.get("uid") else None
    return run_job(DATA, jobs, job_id, process_fn, commit=volume.commit, reload=volume.reload, on_fail=refund)


def _load_pieces(src, plan):
    import numpy as np
    volume.reload()
    out = []
    folder = Path(src).parent / "pieces"
    for i, (a, b) in enumerate(plan):
        with np.load(folder / f"{i}.npz") as z:
            out.append((a, b, {k: z[k] for k in z.files}))
    return out


def parallel_separate(job_id, src, progress, quality=None):
    """Without a GPU: cut the song into overlapping pieces, separate them all at once on
    separate machines, then join them (pipeline/chunked.py). A short song is one piece."""
    quality = quality or QUALITY
    import numpy as np
    from pipeline.audio import SR, load_audio
    from pipeline.chunked import plan_chunks, stitch
    from pipeline.separate import merge_small_parts
    mix = load_audio(src)
    plan = plan_chunks(mix.shape[1], SR)
    progress("separating", 6)
    volume.commit()  # the pieces' machines read the uploaded song from the shared volume
    done = 0
    for _ in separate_chunk.map([job_id] * len(plan), [str(src)] * len(plan), range(len(plan)),
                                [a for a, _ in plan], [b for _, b in plan], [quality] * len(plan), order_outputs=False):
        done += 1
        progress("separating", 6 + int(50 * done / len(plan)))
    pieces = _load_pieces(src, plan)
    folder = Path(src).parent / "pieces"
    if len(plan) == 1:
        stems = pieces[0][2]
    else:
        stems = stitch(pieces, mix.shape[1], SR)
    stems = stems if quality == "basic" else merge_small_parts(stems)
    if quality == "basic":
        stems["_basic"] = True
    import shutil
    shutil.rmtree(folder, ignore_errors=True)
    return stems


@app.function(image=gpu_image, cpu=8.0, memory=12288, timeout=30 * 60, volumes={DATA: volume}, max_containers=PIECES_MAX)
def separate_chunk(job_id: str, src: str, i: int, a: int, b, quality: str = None):
    """One piece of a song: the full separation, guitar and piano kept (decided later for the whole song)."""
    import numpy as np
    from pipeline.audio import load_audio, SR
    from pipeline.separate import separate
    volume.reload()
    mix = load_audio(src)[:, a:b]
    stems = separate(mix, SR, quality=quality or QUALITY, keep_all_parts=True)
    stems.pop("_basic", None)
    folder = Path(src).parent / "pieces"
    folder.mkdir(exist_ok=True)
    np.savez(folder / f"{i}.npz", **{k: v.astype(np.float32) for k, v in stems.items()})
    volume.commit()
    return i


@app.function(image=gpu_image, cpu=8.0, memory=16384, timeout=60 * 60, volumes={DATA: volume}, max_containers=2)
def separate_whole(job_id: str, src: str, quality: str):
    """Backup: the whole song on one big machine, only if the pieces failed."""
    return separate_chunk.local(job_id, src, 0, 0, None, quality)


@app.function(image=render_image, cpu=(8.0, float(RENDER_CPUS)), memory=(4096, 8192), volumes={DATA: volume},
              timeout=20 * 60, scaledown_window=20)
def render_task(kind: str, job_id: str, params: dict):
    """Key changes and mix downloads: ffmpeg + Rubber Band on CPU, no GPU needed. Every piece of
    every part runs at once, one per processor: Modal bills processor-seconds, so 32 processors
    for 7 seconds cost the same as 6 for 40 seconds, and the person waits far less."""
    from backend.webapp import run_render
    return run_render(DATA, jobs, kind, job_id, params, commit=volume.commit, reload=volume.reload)


# Lead and backing vocals: a big model, quick on a GPU (on CPU it takes many minutes, so it gets a big machine)
@app.function(image=gpu_image, gpu=GPU, cpu=4.0 if GPU else 8.0, memory=16384, volumes={DATA: volume}, timeout=60 * 60,
              scaledown_window=30,   # rarely used now: the vocal split runs inside the song's own job
              max_containers=4)
def voices_task(kind: str, job_id: str, params: dict):
    from backend.webapp import run_render
    return run_render(DATA, jobs, kind, job_id, params, commit=volume.commit, reload=volume.reload)


# The web server streams every part to the player at once: it may use up to 2 cores and 2 GB while
# busy (Modal's default of an eighth of a core made Play crawl), but reserves only a quarter core and
# 512 MB, so waiting costs almost nothing; it stays up 2 minutes after the last request, then stops.
@app.function(image=web_image, volumes={DATA: volume}, timeout=10 * 60, secrets=secrets,
              cpu=(0.25, 2.0), memory=(512, 2048), scaledown_window=120)
@modal.concurrent(max_inputs=50)
@modal.asgi_app()
def web():
    import os
    from backend.webapp import create_app
    from backend.accounts import Accounts
    wh = os.environ.get("PAYSTACK_WEBHOOK_SECRET", "")
    return create_app(DATA, jobs, spawn=lambda job_id: process_job.spawn(job_id),
                      reload=volume.reload, commit=volume.commit, site_dir=SITE,
                      accounts=Accounts(account_store()), paystack=_paystack(), webhook_secret="" if wh == "none" else wh,
                      spawn_render=lambda kind, job_id, params: (voices_task if kind == "voices" else render_task).spawn(kind, job_id, params))


@app.function(image=web_image, volumes={DATA: volume}, schedule=modal.Cron("17 3 * * *"))
def cleanup():
    from backend.webapp import cleanup as do_cleanup
    volume.reload()
    print("removed", do_cleanup(DATA, jobs, commit=volume.commit), "old jobs")
    from backend.durable import backup
    print("backed up accounts to", backup(f"{DATA}/accounts", f"{DATA}/backups"))
    volume.commit()
    # make sure every account, payment and session is also on the volume (older ones were Dict-only)
    from backend.durable import PERSIST
    store, n = account_store(), 0
    for k, v in users.items():
        if isinstance(k, str) and k.startswith(PERSIST) and not store._path(k).is_file():
            store._write(k, v)
            n += 1
    print("saved", n, "accounts records to the volume")
