"""Audio loading/saving helpers shared by the pipeline."""
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 44100


def load_audio(path, sr=SR):
    """Load any audio file (mp3, wav, m4a, ...) as float32 stereo, shape (2, n)."""
    path = str(path)
    cmd = ["ffmpeg", "-v", "error", "-i", path, "-f", "f32le", "-ac", "2", "-ar", str(sr), "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    audio = np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).T.copy()
    if audio.shape[1] == 0:
        raise ValueError("The file contains no audio.")
    return audio


def to_mono(audio):
    return audio.mean(axis=0) if audio.ndim == 2 else audio


def save_wav(path, audio, sr=SR):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    data = audio.T if audio.ndim == 2 else audio
    peak = float(np.max(np.abs(data))) if data.size else 0.0
    if peak > 0.999:  # prevent clipping, keep relative levels otherwise
        data = data * (0.999 / peak)
    # FLAC (lossless, ~half the size) for long stems, 24-bit WAV for short loops/clicks
    subtype = "PCM_24"                                    # 24-bit, for studio use (FLAC and WAV)
    sf.write(str(path), data, sr, subtype=subtype)
    return str(path)


def save_mp3_preview(wav_path, bitrate="256k"):
    mp3 = str(Path(wav_path).with_suffix(".mp3"))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav_path), "-b:a", bitrate, mp3], check=True)
    return mp3


def save_stream(wav_path, kbps=96):
    """A light AAC copy for listening in the app (about a quarter of the 320k MP3's size).
    Downloads stay full quality; this one only has to sound good while practising."""
    m4a = str(Path(wav_path).with_suffix(".m4a"))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav_path), "-c:a", "aac", "-b:a", f"{kbps}k",
                    "-movflags", "+faststart", m4a], check=True)
    return m4a


def rms(x):
    return float(np.sqrt(np.mean(np.square(x)))) if x.size else 0.0
