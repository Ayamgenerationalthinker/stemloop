"""Clean stem separation, in a chain built to keep bleed out:

1. BS-RoFormer (top vocal model)      song  -> vocals + instrumental (no voice)
2. Demucs htdemucs_ft                 instrumental -> drums, bass, other
   (separating from the *instrumental* means no voice can leak into drums/bass)
3. Demucs htdemucs_6s                 instrumental -> guitar, piano
4. Drum clean-up pass                 drums run through htdemucs_ft again; anything that
                                      isn't drums (left-over keys, shakers in 'other') is removed

Outputs: vocals, instrumental, drums, bass, guitar, piano, other.
"""
import os
import tempfile

import numpy as np
import soundfile as sf
import torch

VOCAL_MODEL = os.environ.get("STEMLOOP_VOCAL_MODEL", "model_bs_roformer_ep_317_sdr_12.9755.ckpt")
MODEL_DIR = os.environ.get("STEMLOOP_MODEL_DIR", "/models")
_MODELS = {}


def _demucs(name, device):
    if name not in _MODELS:
        from demucs.pretrained import get_model
        m = get_model(name)
        m.eval()
        _MODELS[name] = m
    return _MODELS[name].to(device)


def _run_demucs(name, audio, sr, device, shifts):
    from demucs.apply import apply_model
    model = _demucs(name, device)
    assert sr == model.samplerate, "audio must be at the model sample rate"
    wav = torch.from_numpy(np.ascontiguousarray(audio)).float()
    ref = wav.mean(0)
    mean, std = ref.mean(), ref.std() + 1e-8
    with torch.no_grad():
        out = apply_model(model, ((wav - mean) / std)[None], device=device, shifts=shifts, split=True, overlap=0.25)[0]
    out = out * std + mean
    return {src: out[i].cpu().numpy().astype(np.float32) for i, src in enumerate(model.sources)}


def _vocals_split(audio, sr):
    """BS-RoFormer vocal / instrumental split. Returns (vocals, instrumental) or None."""
    try:
        from audio_separator.separator import Separator
    except Exception:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "mix.wav")
        sf.write(src, audio.T, sr, subtype="FLOAT")
        if "roformer" not in _MODELS:
            sep = Separator(output_dir=tmp, output_format="WAV", model_file_dir=MODEL_DIR)
            sep.load_model(model_filename=VOCAL_MODEL)
            _MODELS["roformer"] = sep
        sep = _MODELS["roformer"]
        sep.output_dir = tmp
        if getattr(sep, "model_instance", None) is not None:
            sep.model_instance.output_dir = tmp
        paths = [p if os.path.isabs(p) else os.path.join(tmp, p) for p in sep.separate(src)]
        out = {}
        for p in paths:
            y, file_sr = sf.read(p, dtype="float32", always_2d=True)
            assert file_sr == sr
            key = "vocals" if "(vocals)" in os.path.basename(p).lower() else "instrumental"
            out[key] = y.T[:, : audio.shape[1]]
    if "vocals" not in out:
        return None
    voc = out["vocals"]
    inst = out.get("instrumental", audio - voc)
    return voc, inst


def _drum_cleanup(drums, sr, device, shifts):
    """Second pass on the drum stem: keep only what the model is sure is drums."""
    again = _run_demucs("htdemucs_ft", drums, sr, device, shifts)
    return again["drums"]


def separate(audio, sr, quality="high", device=None):
    """audio: float32 (2, n) at 44.1 kHz. Returns dict of stem name -> (2, n) array."""
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    shifts = 2 if device == "cuda" else 0

    if quality != "high":
        # fast mode (CPU): one pass of the 6-stem model
        six = _run_demucs("htdemucs_6s", audio, sr, device, shifts)
        return {
            "vocals": six["vocals"],
            "instrumental": (audio - six["vocals"]).astype(np.float32),
            "drums": six["drums"], "bass": six["bass"],
            "guitar": six["guitar"], "piano": six["piano"], "other": six["other"],
        }

    split = _vocals_split(audio, sr)
    if split is not None:
        vocals, instrumental = split
    else:  # fallback: Demucs does the vocal split too
        ft = _run_demucs("htdemucs_ft", audio, sr, device, shifts)
        vocals = ft["vocals"]
        instrumental = audio - vocals

    ft = _run_demucs("htdemucs_ft", instrumental, sr, device, shifts)
    six = _run_demucs("htdemucs_6s", instrumental, sr, device, shifts)
    drums = _drum_cleanup(ft["drums"], sr, device, shifts)
    return {
        "vocals": vocals,
        "instrumental": instrumental,
        "drums": drums,
        "bass": ft["bass"],
        "guitar": six["guitar"],
        "piano": six["piano"],
        "other": six["other"],
    }


def stem_presence(stems):
    """Loudness of each instrument stem relative to the loudest one (0..1)."""
    levels = {k: float(np.sqrt(np.mean(v ** 2))) for k, v in stems.items() if k != "instrumental"}
    top = max(levels.values()) or 1.0
    return {k: round(v / top, 3) for k, v in levels.items()}
