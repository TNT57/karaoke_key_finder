"""Step 3 — split the song into singer voice + music only (demucs htdemucs, two stems).

original.wav -> vocals.wav + music.wav (demucs calls it no_vocals.wav).
Runs demucs in a separate process, so the GPU memory is freed afterwards (4 GB VRAM).
If the GPU runs out of memory, it tries the CPU (slower).
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MODEL = "htdemucs"


def _run_demucs(src: Path, out_dir: Path, device: str) -> subprocess.CompletedProcess:
    cmd = [sys.executable, "-m", "demucs", "-n", MODEL, "--two-stems", "vocals",
           "-d", device, "-o", str(out_dir), str(src)]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def separate(song_folder: Path, device: str | None = None) -> tuple[Path, Path]:
    """Cached: skips if vocals.wav and music.wav already exist."""
    song_folder = Path(song_folder)
    vocals, music = song_folder / "vocals.wav", song_folder / "music.wav"
    if vocals.exists() and music.exists():
        return vocals, music
    src = song_folder / "original.wav"
    if not src.exists():
        raise FileNotFoundError(f"{src} not found — download first")
    if device is None:
        import torch
        device = "cuda" if torch.cuda.is_available() else "cpu"

    devices = [device] + (["cpu"] if device != "cpu" else [])
    last_err = ""
    for dev in devices:
        with tempfile.TemporaryDirectory(dir=song_folder) as tmp:
            r = _run_demucs(src, Path(tmp), dev)
            stem_dir = Path(tmp) / MODEL / src.stem
            v, nv = stem_dir / "vocals.wav", stem_dir / "no_vocals.wav"
            if r.returncode == 0 and v.exists() and nv.exists():
                shutil.move(str(v), str(song_folder / "vocals.part.wav"))
                shutil.move(str(nv), str(song_folder / "music.part.wav"))
                os.replace(song_folder / "vocals.part.wav", vocals)
                os.replace(song_folder / "music.part.wav", music)
                return vocals, music
            last_err = (r.stderr or r.stdout or "")[-2000:]
    raise RuntimeError(f"demucs failed: {last_err}")
