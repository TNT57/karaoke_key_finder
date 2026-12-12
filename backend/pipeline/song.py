"""The whole flow for one song, used by both cli.py and api.py.

prepare(video_id)            steps 2–5: download, separate, read singer notes, find hardest part
analyze(video_id, rec_file)  steps 7–8: read user notes, compare -> shift + confidence
karaoke(video_id, shift)     step 10: shifted music-only track (MP3, cached)
quick(video_id, shift)       Quick mode: shift the downloaded audio itself (no splitting)
"""
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import numpy as np

from . import audio, compare, download, pitch, section, separate, shift, view
from .paths import song_dir

MAX_SHIFT = 12
Progress = Callable[[str, float], None]   # (step name, 0..1 overall progress)

STEPS = [  # (name, share of total time — rough, for the progress bar)
    ("downloading", 0.15),
    ("separating", 0.45),
    ("reading_notes", 0.30),
    ("finding_part", 0.10),
]


def _noop(step: str, frac: float) -> None:
    pass


def is_prepared(video_id: str) -> bool:
    d = song_dir(video_id)
    return all((d / f).exists() for f in ("original.wav", "vocals.wav", "music.wav",
                                          "singer_pitch.npz", "section.json", "section_clip.wav"))


def prepare(video_id: str, progress: Progress = _noop) -> dict:
    """Steps 2–5 (each cached). Returns meta + section + timings."""
    folder = song_dir(video_id)
    timings = {}
    done = 0.0

    def step(name, fn):
        nonlocal done
        progress(name, done)
        t0 = time.time()
        out = fn()
        timings[name] = round(time.time() - t0, 1)
        done += dict(STEPS)[name]
        return out

    step("downloading", lambda: download.download(video_id))
    step("separating", lambda: separate.separate(folder))
    midi = step("reading_notes", lambda: pitch.singer_pitch(folder))
    sec = step("finding_part", lambda: section.make_section(folder, midi))
    plot = folder / "pitch_plot.png"
    if not plot.exists():
        meta = download.read_meta(video_id) or {}
        pitch.plot_pitch(midi, plot, title=meta.get("title", video_id),
                         section=(sec["start_s"], sec["end_s"]))
    progress("ready", 1.0)
    return {"video_id": video_id, "meta": download.read_meta(video_id), "section": sec, "timings": timings}


def prepare_quick(video_id: str, progress: Progress = _noop) -> dict:
    """Quick mode: download only."""
    progress("downloading", 0.0)
    download.download(video_id)
    progress("ready", 1.0)
    return {"video_id": video_id, "meta": download.read_meta(video_id)}


def choose_part(video_id: str, start_s: float) -> dict:
    """The user picked another 15 s part to sing (e.g. the highest one is a wordless ad-lib).
    Rewrites section.json + section_clip.wav; the next recording is compared with this part."""
    if not is_prepared(video_id):
        raise RuntimeError("Song not prepared yet.")
    folder = song_dir(video_id)
    return section.choose_section(folder, pitch.singer_pitch(folder), start_s)


def singer_part(video_id: str) -> np.ndarray:
    folder = song_dir(video_id)
    midi = pitch.singer_pitch(folder)
    sec = json.loads((folder / "section.json").read_text(encoding="utf-8"))
    return section.singer_part(midi, sec)


def analyze(video_id: str, recording: Path, keep: bool = True) -> dict:
    """Steps 7–8: any audio format -> 16 kHz mono wav -> pitch -> brain."""
    if not is_prepared(video_id):
        raise RuntimeError("Song is not prepared yet.")
    folder = song_dir(video_id)
    rec_dir = folder / "recordings"
    rec_dir.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    wav = rec_dir / f"rec_{stamp}.wav"
    audio.to_wav(recording, wav, sr=pitch.SR, channels=1)
    user = pitch.pitch_from_file(wav)
    midi = pitch.singer_pitch(folder)
    sec = json.loads((folder / "section.json").read_text(encoding="utf-8"))
    result = compare.compare(section.singer_part(midi, sec), user)
    result["overlay"] = view.overlay(midi, sec, result.pop("aligned_user"))
    result["messages"] = [compare.REASON_TEXT[r] for r in result["reasons"]]
    result["recording"] = wav.name
    if keep:  # kept for calibrating the thresholds on real voices (data/ is gitignored)
        (rec_dir / f"rec_{stamp}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    else:
        wav.unlink(missing_ok=True)
    return result


def _check_shift(semitones: int) -> int:
    s = int(semitones)
    if abs(s) > MAX_SHIFT:
        raise ValueError(f"Shift must be between -{MAX_SHIFT} and +{MAX_SHIFT}.")
    return s


def karaoke(video_id: str, semitones: int) -> Path:
    """Music-only track (from demucs) shifted by N semitones."""
    s = _check_shift(semitones)
    folder = song_dir(video_id)
    return shift.shift_file(folder / "music.wav", s, folder / shift.karaoke_name(s, "karaoke"))


def quick(video_id: str, semitones: int) -> Path:
    """Quick mode: the downloaded audio itself (e.g. a karaoke video) shifted by N semitones."""
    s = _check_shift(semitones)
    folder = song_dir(video_id)
    download.download(video_id)
    return shift.shift_file(folder / "original.wav", s, folder / shift.karaoke_name(s, "quick"))
