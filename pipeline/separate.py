"""Stem separation and loop extraction.

high (GPU): BS-RoFormer vocals -> Demucs htdemucs_ft on the instrumental -> DrumSep
Both: guitar and piano are taken out of "other" with htdemucs_6s when they are really there.
fast (CPU): Demucs htdemucs_ft on the song -> DrumSep
The loop = the drum stem without kick, snare and cymbal crashes, then cleaned
(bleed suppression against every other separated part, and a gate between hits).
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



UVR_PEAK = 0.5   # level we hand the separator, so it never rescales anything itself


def uvr_separate(audio, sr, model_file, key=None, model_dir=None):
    """Run an audio-separator model and return {output name (lower case): (channels, samples)}
    at exactly the level of `audio`. Left alone, audio-separator turns loud songs down (to a 0.9
    peak), turns each output down again on its own, and saves 16-bit: the parts then don't add
    back up to the song (a lead/backing split left part of the lead in the backing) and lose detail.
    Here the input goes in at a safe level as 32-bit float and every output is brought back up."""
    from audio_separator.separator import Separator
    key = key or model_file
    peak = float(np.abs(audio).max()) or 1.0
    scale = UVR_PEAK / peak
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "in.wav")
        sf.write(src, (audio * scale).T, sr, subtype="FLOAT")
        if key not in _MODELS:
            sep = Separator(output_dir=tmp, output_format="WAV", model_file_dir=model_dir or MODEL_DIR,
                            normalization_threshold=1.0, use_soundfile=True)
            sep.load_model(model_filename=model_file)
            _MODELS[key] = sep
        sep = _MODELS[key]
        sep.output_dir = tmp
        if getattr(sep, "model_instance", None) is not None:
            sep.model_instance.output_dir = tmp
        out = {}
        for p in sep.separate(src):
            p = p if os.path.isabs(p) else os.path.join(tmp, p)
            y, file_sr = sf.read(p, dtype="float32", always_2d=True)
            assert file_sr == sr, "separator changed the sample rate"
            y = y.T[:, : audio.shape[1]]
            if y.shape[1] < audio.shape[1]:
                y = np.pad(y, ((0, 0), (0, audio.shape[1] - y.shape[1])))
            name = os.path.basename(p).lower()
            out[name] = (y / scale).astype(np.float32)
    return out


def _vocals_split(audio, sr):
    """BS-RoFormer vocal / instrumental split. Returns (vocals, instrumental) or None."""
    try:
        import audio_separator  # noqa: F401
    except Exception:
        return None
    out = uvr_separate(audio, sr, VOCAL_MODEL, "roformer")
    voc = next((y for n, y in out.items() if "(vocals)" in n), None)
    if voc is None:
        return None
    return voc, (audio - voc).astype(np.float32)


DRUMSEP_MODEL = "MDX23C-DrumSep-aufr33-jarredou.ckpt"
KIT = ("kick", "snare", "toms", "hh", "ride", "crash")


def _drumsep(drums, sr):
    """Split the drum stem into kick, snare, toms, hh, ride, crash (MDX23C DrumSep)."""
    out = uvr_separate(drums, sr, DRUMSEP_MODEL, "drumsep")
    return {k: y for n, y in out.items() for k in KIT if f"({k})" in n}


MIN_SHARE = 0.12


def merge_small_parts(stems, min_share=MIN_SHARE):
    """Guitar or piano that carry too little of the "other" sound go back into "other".
    Used after joining pieces of a song, so the decision is made once for the whole song."""
    parts = [k for k in ("guitar", "piano") if k in stems]
    if not parts:
        return stems
    full = stems["other"] + sum(stems[k] for k in parts)
    total = float(np.sqrt(np.mean(full ** 2))) + 1e-9
    for k in parts:
        if float(np.sqrt(np.mean(stems[k] ** 2))) / total < min_share:
            stems["other"] = (stems["other"] + stems.pop(k)).astype(np.float32)
    return stems


def split_other(other, sr, device, shifts, min_share=MIN_SHARE, keep_all=False):
    """Take guitar and piano out of the "other" part (Demucs htdemucs_6s on that part only).

    A part is kept only if it carries a real share of "other"; otherwise it stays in "other".
    "other" keeps whatever is left, so the parts still add up to the song.
    """
    try:
        six = _run_demucs("htdemucs_6s", other, sr, device, shifts)
    except Exception:
        return {}
    total = float(np.sqrt(np.mean(other ** 2))) + 1e-9
    out, rest = {}, other.copy()
    for k in ("guitar", "piano"):
        part = six.get(k)
        if part is None:
            continue
        if keep_all or float(np.sqrt(np.mean(part ** 2))) / total >= min_share:
            out[k] = part.astype(np.float32)
            rest = rest - part
    if out:
        out["other"] = rest.astype(np.float32)
    return out


def separate(audio, sr, quality="high", device=None, progress=lambda stage, pct: None, keep_all_parts=False):
    """audio: float32 (2, n) at 44.1 kHz.

    Returns stems: vocals, instrumental, drums, bass, other, loop
    (loop = the song's own percussion loop with the drum kit and all bleed removed).
    """
    from .loopclean import clean_loop
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    shifts = 1 if device == "cuda" else 0

    if quality == "basic":
        # free plan: one quick model (about a quarter of the work), vocals and the rest only
        hd = _run_demucs("htdemucs", audio, sr, device, 0)
        vocals = hd["vocals"]
        return {"vocals": vocals, "instrumental": (audio - vocals).astype(np.float32),
                "drums": hd["drums"], "bass": hd["bass"], "other": hd["other"], "_basic": True}
    split = _vocals_split(audio, sr) if quality == "high" else None
    if split is not None:
        vocals, instrumental = split
        ft = _run_demucs("htdemucs_ft", instrumental, sr, device, shifts)
    else:
        ft = _run_demucs("htdemucs_ft", audio, sr, device, shifts)
        vocals = ft["vocals"]
        instrumental = (audio - vocals).astype(np.float32)
    stems = {"vocals": vocals, "instrumental": instrumental,
             "drums": ft["drums"], "bass": ft["bass"], "other": ft["other"]}
    if os.environ.get("STEMLOOP_EXTRA_PARTS", "1") == "1":
        progress("finding guitar and piano", 42)
        stems.update(split_other(ft["other"], sr, device, shifts, keep_all=keep_all_parts))
    if os.environ.get("STEMLOOP_LOOP", "0") != "1":  # loop still in development: stems only
        return stems
    progress("taking out the loop", 40)
    kit = _drumsep(ft["drums"], sr)
    raw_loop = kit["toms"] + kit["hh"] + kit["ride"]
    progress("cleaning the loop", 52)
    refs = [vocals, ft["bass"], ft["other"], kit["kick"], kit["snare"], kit["crash"]]
    stems["loop"] = clean_loop(raw_loop, refs, sr)
    return stems


def stem_presence(stems):
    """Loudness of each instrument stem relative to the loudest one (0..1)."""
    levels = {k: float(np.sqrt(np.mean(v ** 2))) for k, v in stems.items() if k not in ("instrumental", "loop", "_basic")}
    top = max(levels.values()) or 1.0
    return {k: round(v / top, 3) for k, v in levels.items()}
