"""Where files live. Every song gets its own cache folder: data/songs/<youtube_video_id>/."""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("KKF_DATA_DIR", PROJECT_ROOT / "data"))
SONGS_DIR = DATA_DIR / "songs"


def song_dir(video_id: str) -> Path:
    d = SONGS_DIR / video_id
    d.mkdir(parents=True, exist_ok=True)
    return d
