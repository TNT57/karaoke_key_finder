"""Where files live. Every song gets its own cache folder: data/songs/<youtube_video_id>/."""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("KKF_DATA_DIR", PROJECT_ROOT / "data"))
SONGS_DIR = DATA_DIR / "songs"

# Keep big model downloads on drive D (C: is small). Nathan's user env vars already say this;
# these defaults only help when the server is started from a shell that does not have them.
_CACHE = PROJECT_ROOT.parent / "_cache"
if _CACHE.is_dir():
    os.environ.setdefault("TORCH_HOME", str(_CACHE / "torch"))
    os.environ.setdefault("HF_HOME", str(_CACHE / "huggingface"))


def song_dir(video_id: str) -> Path:
    d = SONGS_DIR / video_id
    d.mkdir(parents=True, exist_ok=True)
    return d
