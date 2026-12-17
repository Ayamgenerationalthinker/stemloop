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
# Empty = run on CPUs: no card needed on Modal, slower, uses the faster single-model chain.
GPU = os.environ.get("STEMLOOP_GPU", "").strip() or None
QUALITY = "high" if GPU else "fast"

ROOT = Path(__file__).resolve().parent.parent
DATA = "/data"
SITE = "/site"
MODEL_DIR = "/models"


def download_models():
    """Bake all model weights into the image so a job starts fast."""
    from demucs.pretrained import get_model
    get_model("htdemucs_ft")
    get_model("htdemucs_6s")
    from audio_separator.separator import Separator
    Separator(model_file_dir=MODEL_DIR).load_model(model_filename="model_bs_roformer_ep_317_sdr_12.9755.ckpt")
    from beat_this.inference import File2Beats
    File2Beats(checkpoint_path="final0", device="cpu", dbn=False)


gpu_image = (
    modal.Image.debian_slim(python_version="3.13")
    .apt_install("ffmpeg")
    .pip_install(
        "torch", "torchaudio", "demucs==4.1.0", "librosa==1.1.0", "soundfile", "scipy", "numpy",
        "tqdm", "einops", "soxr", "rotary-embedding-torch", "beat-this", "audio-separator[gpu]",
        "audioread", "standard-aifc", "standard-sunau",
        "fastapi[standard]",
    )
    .env({"STEMLOOP_MODEL_DIR": MODEL_DIR, "STEMLOOP_KIT": "/kit"})
    .run_function(download_models)
    .add_local_dir(str(ROOT / "pipeline" / "samples"), "/kit")
    .add_local_python_source("pipeline", "backend")
)

web_image = (
    modal.Image.debian_slim(python_version="3.13")
    .pip_install("fastapi[standard]")
    .add_local_dir(str(ROOT / "web" / "out"), SITE)
    .add_local_python_source("backend")
)

app = modal.App("stemloop")
volume = modal.Volume.from_name("stemloop-data", create_if_missing=True)
jobs = modal.Dict.from_name("stemloop-jobs", create_if_missing=True)


@app.function(image=gpu_image, gpu=GPU, cpu=None if GPU else 8.0, memory=None if GPU else 16384,
              timeout=(20 if GPU else 60) * 60, volumes={DATA: volume}, max_containers=4)
def process_job(job_id: str):
    from backend.webapp import run_job
    from pipeline.process import process

    def process_fn(src, out_dir, progress):
        return process(src, out_dir, quality=QUALITY, progress=progress)

    return run_job(DATA, jobs, job_id, process_fn, commit=volume.commit, reload=volume.reload)


@app.function(image=web_image, volumes={DATA: volume}, timeout=10 * 60)
@modal.concurrent(max_inputs=50)
@modal.asgi_app()
def web():
    from backend.webapp import create_app
    return create_app(DATA, jobs, spawn=lambda job_id: process_job.spawn(job_id),
                      reload=volume.reload, commit=volume.commit, site_dir=SITE)


@app.function(image=web_image, volumes={DATA: volume}, schedule=modal.Cron("17 3 * * *"))
def cleanup():
    from backend.webapp import cleanup as do_cleanup
    volume.reload()
    print("removed", do_cleanup(DATA, jobs, commit=volume.commit), "old jobs")
