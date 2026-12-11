"""Small audio helpers: ffmpeg conversion, loading, saving."""
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf


def ffmpeg_bin() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    winget = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe"
    if winget.exists():
        return str(winget)
    raise RuntimeError("ffmpeg not found. Install it with: winget install Gyan.FFmpeg")


def run_ffmpeg(args: list[str]) -> None:
    r = subprocess.run([ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", *args],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {r.stderr.strip()[-1500:]}")


def to_wav(src: Path, dst: Path, sr: int | None = None, channels: int | None = None) -> Path:
    """Convert any audio/video file to 16-bit WAV (optionally resample / change channels)."""
    dst = Path(dst)
    tmp = dst.with_name(dst.stem + ".part.wav")
    args = ["-i", str(src), "-vn"]
    if channels:
        args += ["-ac", str(channels)]
    if sr:
        args += ["-ar", str(sr)]
    run_ffmpeg(args + ["-c:a", "pcm_s16le", str(tmp)])
    os.replace(tmp, dst)
    return dst


def wav_to_mp3(src: Path, dst: Path, bitrate: str = "192k") -> Path:
    dst = Path(dst)
    tmp = dst.with_name(dst.stem + ".part.mp3")
    run_ffmpeg(["-i", str(src), "-c:a", "libmp3lame", "-b:a", bitrate, str(tmp)])
    os.replace(tmp, dst)
    return dst


def load(path: Path) -> tuple[np.ndarray, int]:
    """Load audio as float32, shape (samples, channels)."""
    y, sr = sf.read(str(path), dtype="float32", always_2d=True)
    return y, sr


def load_mono_16k(path: Path) -> np.ndarray:
    """Load any audio as mono 16 kHz float32 (for pitch reading)."""
    import librosa
    y, _ = librosa.load(str(path), sr=16000, mono=True)
    return y.astype(np.float32)


def save_wav(path: Path, y: np.ndarray, sr: int) -> Path:
    path = Path(path)
    tmp = path.with_name(path.stem + ".part.wav")
    sf.write(str(tmp), y, sr, subtype="PCM_16")
    os.replace(tmp, path)
    return path
