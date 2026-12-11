"""Step 5 — find the hardest part (highest notes, usually the chorus).

Slide a 15 s window over the singer's pitch (1 s steps). Skip windows with < 40% singing.
Score = 90th percentile of the MIDI notes (how high the high notes are, ignoring glitches).
Near-ties (within 0.3 semitones) go to the window with the highest mean note, so the
climax sits inside the window, not at its edge.
Save section.json and cut section_clip.wav from the ORIGINAL song (with music),
so the user hears the melody before singing it alone.
"""
import json
import os
from pathlib import Path

import numpy as np

from . import audio
from .pitch import FPS

WINDOW_S = 15
STEP_S = 1
MIN_VOICED = 0.40
PERCENTILE = 90
TIE_SEMITONES = 0.3   # windows this close to the best score count as a tie
MARGIN_S = 5          # extra singer pitch on each side for the brain (compare.py)
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def note_name(midi: float) -> str:
    m = int(round(midi))
    return f"{NOTE_NAMES[m % 12]}{m // 12 - 1}"


def find_section(midi: np.ndarray, window_s: float = WINDOW_S, step_s: float = STEP_S,
                 min_voiced: float = MIN_VOICED) -> dict:
    win, step = int(window_s * FPS), int(step_s * FPS)
    n = len(midi)
    if n < win:  # very short song: use all of it
        starts = [0]
        win = n
    else:
        starts = range(0, n - win + 1, step)
    cands = []  # (score, mean, start, voiced)
    for s in starts:
        w = midi[s:s + win]
        ok = w[np.isfinite(w)]
        voiced = len(ok) / max(1, len(w))
        if voiced < min_voiced or len(ok) == 0:
            continue
        cands.append((float(np.percentile(ok, PERCENTILE)), float(ok.mean()), s, voiced))
    best = None
    if cands:
        # The 90th percentile saturates: every window with >= 10% high notes scores the same,
        # so the climax could sit at the very edge of the window. Among windows within
        # TIE_SEMITONES of the best score, take the one with the most high singing (highest mean).
        top = max(c[0] for c in cands)
        score, _, s, voiced = max((c for c in cands if c[0] >= top - TIE_SEMITONES), key=lambda c: c[1])
        best = {"start_s": s / FPS, "end_s": (s + win) / FPS, "score_midi": round(score, 2),
                "high_note": note_name(score), "voiced_fraction": round(voiced, 3)}
    if best is None:
        if min_voiced > 0.15:   # very sparse vocals: relax once
            return find_section(midi, window_s, step_s, 0.15)
        raise RuntimeError("Could not find a sung part in this song (vocals too quiet or missing).")
    return best


def singer_part(midi: np.ndarray, section: dict, margin_s: float = MARGIN_S) -> np.ndarray:
    """Singer pitch of the section plus a margin on each side (input for the brain)."""
    a = max(0, int((section["start_s"] - margin_s) * FPS))
    b = min(len(midi), int((section["end_s"] + margin_s) * FPS))
    return midi[a:b]


def cut_clip(src_wav: Path, dst_wav: Path, start_s: float, end_s: float, fade_s: float = 0.3) -> Path:
    y, sr = audio.load(src_wav)
    a, b = int(start_s * sr), min(len(y), int(end_s * sr))
    clip = y[a:b].copy()
    f = min(int(fade_s * sr), len(clip) // 2)
    if f > 0:
        ramp = np.linspace(0, 1, f, dtype=np.float32)[:, None]
        clip[:f] *= ramp
        clip[-f:] *= ramp[::-1]
    return audio.save_wav(dst_wav, clip, sr)


def make_section(song_folder: Path, midi: np.ndarray, force: bool = False) -> dict:
    """Cached: section.json + section_clip.wav."""
    song_folder = Path(song_folder)
    js, clip = song_folder / "section.json", song_folder / "section_clip.wav"
    if js.exists() and clip.exists() and not force:
        return json.loads(js.read_text(encoding="utf-8"))
    sec = find_section(midi)
    cut_clip(song_folder / "original.wav", clip, sec["start_s"], sec["end_s"])
    tmp = song_folder / "section.part.json"
    tmp.write_text(json.dumps(sec, indent=2), encoding="utf-8")
    os.replace(tmp, js)
    return sec
