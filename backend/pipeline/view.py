"""Chart data for the website: what the app "heard", so the user can see and check it.

song_view(video_id)   whole-song note line (with the chosen part marked) + the chosen part's notes
                      + how long each note is sung (bar chart)
overlay(...)          after the user sings: singer's notes + the user's notes moved by the found shift
"""

import numpy as np

from .compare import DOWN, blocks
from .paths import song_dir
from .pitch import FPS, singer_pitch
from .section import MARGIN_S, make_section, note_name
from .voice import song_range

VIEW_FPS = FPS // DOWN          # 20 points per second for the part (50 ms)
OVERVIEW_FACTOR = 25            # 4 points per second for the whole song


def _line(midi: np.ndarray, factor: int) -> list:
    """Median per block; silence -> None (the chart leaves a gap)."""
    return [None if not np.isfinite(v) else round(float(v), 2) for v in blocks(midi, factor)]


def note_seconds(midi: np.ndarray) -> list[dict]:
    """How long each note (rounded to the nearest semitone) is sung, lowest note first."""
    ok = np.asarray(midi, float)
    ok = ok[np.isfinite(ok)]
    if not len(ok):
        return []
    notes, counts = np.unique(np.round(ok).astype(int), return_counts=True)
    return [{"midi": int(n), "name": note_name(n), "seconds": round(float(c) / FPS, 2)} for n, c in zip(notes, counts)]


def song_view(video_id: str) -> dict:
    folder = song_dir(video_id)
    midi = singer_pitch(folder)
    sec = make_section(folder, midi)        # cached; adds 'candidates' to songs saved before they existed
    a, b = int(sec["start_s"] * FPS), int(sec["end_s"] * FPS)
    part = midi[a:b]
    voiced = part[np.isfinite(part)]
    return {
        "section": sec,
        "range": song_range(folder, midi),      # lowest / highest note of the whole song and where they are
        "duration_s": round(len(midi) / FPS, 1),
        "overview": {"fps": FPS / OVERVIEW_FACTOR, "notes": _line(midi, OVERVIEW_FACTOR)},
        "part": {"fps": VIEW_FPS, "start_s": sec["start_s"], "notes": _line(part, DOWN)},
        "histogram": note_seconds(part),
        "low_note": note_name(np.percentile(voiced, 10)) if len(voiced) else None,
        "high_note": sec["high_note"],
        "top_note": note_name(np.percentile(voiced, 99)) if len(voiced) else None,
    }


def overlay(midi: np.ndarray, sec: dict, aligned_user: list) -> dict:
    """Singer's notes around the part (same span the brain used) + the user's aligned notes.
    Times are seconds from the start of the part (the margin before it is negative)."""
    a = max(0, int((sec["start_s"] - MARGIN_S) * FPS))
    b = min(len(midi), int((sec["end_s"] + MARGIN_S) * FPS))
    t0 = round(a / FPS - sec["start_s"], 2)
    return {
        "fps": VIEW_FPS,
        "t0": t0,
        "part_s": round(sec["end_s"] - sec["start_s"], 2),
        "singer": _line(midi[a:b], DOWN),
        "user": [[round(t + t0, 2), m] for t, m in aligned_user],
    }
