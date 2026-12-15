"""Step 5 — find the hardest part (highest notes, usually the chorus).

Slide a 15 s window over the singer's pitch (1 s steps). Skip windows with < 50% singing, and windows
that do not start with singing (the user hears silence, then has to guess when to start).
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
MIN_VOICED = 0.50     # was 0.40 (spec); real test 2026-12-13: 40%-windows were a talking intro / mostly silence
MAX_LEAD_S = 1.0      # the part must start with singing (within 1 s), not with a long silence
PERCENTILE = 90
TIE_SEMITONES = 0.3   # windows this close to the best score count as a tie
MARGIN_S = 5          # extra singer pitch on each side for the brain (compare.py)
RULE = 4              # bump when the part rule changes: saved parts made by an older rule are redone
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def note_name(midi: float) -> str:
    m = int(round(midi))
    return f"{NOTE_NAMES[m % 12]}{m // 12 - 1}"


def find_section(midi: np.ndarray, window_s: float = WINDOW_S, step_s: float = STEP_S,
                 min_voiced: float = MIN_VOICED) -> dict:
    return find_candidates(midi, 1, window_s, step_s, min_voiced)[0]


def lead_silence_s(w: np.ndarray) -> float:
    """Seconds until singing really starts in w (first 0.5 s with >= 60% sung frames)."""
    v = np.isfinite(w).astype(float)
    k = FPS // 2
    if len(v) < k:
        return 0.0 if v.mean() >= 0.6 else len(v) / FPS
    run = np.convolve(v, np.ones(k), "valid") / k
    hit = np.flatnonzero(run >= 0.6)
    return hit[0] / FPS if len(hit) else len(w) / FPS


def _window(midi: np.ndarray, s: int, win: int) -> dict:
    """Section dict for the window starting at frame s (same fields as find_section)."""
    w = midi[s:s + win]
    ok = w[np.isfinite(w)]
    score = float(np.percentile(ok, PERCENTILE)) if len(ok) else float("nan")
    return {"start_s": s / FPS, "end_s": (s + len(w)) / FPS, "score_midi": round(score, 2),
            "high_note": note_name(score) if len(ok) else "-", "voiced_fraction": round(len(ok) / max(1, len(w)), 3)}


def find_candidates(midi: np.ndarray, n: int = 3, window_s: float = WINDOW_S, step_s: float = STEP_S,
                    min_voiced: float = MIN_VOICED, max_lead_s: float | None = MAX_LEAD_S) -> list[dict]:
    """Up to n high parts that do not overlap, best first. The first one is THE section.
    Why more than one: the highest part is sometimes an ad-lib ("ngân", "hú") with no words,
    which the user cannot sing alone. The website lets the user switch to the next one."""
    win, step = int(window_s * FPS), int(step_s * FPS)
    total = len(midi)
    if total < win:  # very short song: use all of it
        starts = [0]
        win = total
    else:
        starts = range(0, total - win + 1, step)
    cands = []  # (score, mean, start, voiced)
    for s in starts:
        w = midi[s:s + win]
        ok = w[np.isfinite(w)]
        voiced = len(ok) / max(1, len(w))
        if voiced < min_voiced or len(ok) == 0:
            continue
        if max_lead_s is not None and lead_silence_s(w) > max_lead_s:
            continue
        cands.append((float(np.percentile(ok, PERCENTILE)), float(ok.mean()), s, voiced))
    out = []
    while cands and len(out) < n:
        # The 90th percentile saturates: every window with >= 10% high notes scores the same,
        # so the climax could sit at the very edge of the window. Among windows within
        # TIE_SEMITONES of the best score, take the one with the most high singing (highest mean).
        top = max(c[0] for c in cands)
        score, _, s, voiced = max((c for c in cands if c[0] >= top - TIE_SEMITONES), key=lambda c: c[1])
        out.append({"start_s": s / FPS, "end_s": (s + win) / FPS, "score_midi": round(score, 2),
                    "high_note": note_name(score), "voiced_fraction": round(voiced, 3)})
        cands = [c for c in cands if abs(c[2] - s) >= win]      # next part must not overlap
    if not out:
        if min_voiced > 0.15:   # very sparse vocals: relax once
            return find_candidates(midi, n, window_s, step_s, 0.15, None)
        raise RuntimeError("Could not find a sung part in this song (vocals too quiet or missing).")
    return out


def lowest_part(midi: np.ndarray) -> dict:
    """The sung 15 s with the lowest low notes (the mirror of the hardest part)."""
    p = find_section(-np.asarray(midi))
    a, b = int(p["start_s"] * FPS), int(p["end_s"] * FPS)
    return _window(midi, a, b - a)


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


def _write(js: Path, sec: dict) -> None:
    tmp = js.with_name("section.part.json")
    tmp.write_text(json.dumps(sec, indent=2), encoding="utf-8")
    os.replace(tmp, js)


def make_section(song_folder: Path, midi: np.ndarray, force: bool = False) -> dict:
    """Cached: section.json (the chosen part + 'candidates') + section_clip.wav."""
    song_folder = Path(song_folder)
    js, clip = song_folder / "section.json", song_folder / "section_clip.wav"
    if js.exists() and clip.exists() and not force:
        sec = json.loads(js.read_text(encoding="utf-8"))
        if sec.get("rule") == RULE:
            return sec
        if sec.get("chosen_by_user"):         # older rule, but the user picked this part: keep it
            sec.update(candidates=find_candidates(midi), rule=RULE)
            _write(js, sec)
            return sec
    cands = find_candidates(midi)
    sec = dict(cands[0], candidates=cands, rule=RULE)
    cut_clip(song_folder / "original.wav", clip, sec["start_s"], sec["end_s"])
    _write(js, sec)
    return sec


def choose_section(song_folder: Path, midi: np.ndarray, start_s: float) -> dict:
    """The user picked another part (e.g. the highest one is an ad-lib). start_s is clamped to the song."""
    song_folder = Path(song_folder)
    js = song_folder / "section.json"
    old = make_section(song_folder, midi)
    win = int(WINDOW_S * FPS)
    s = int(round(float(start_s) * FPS))
    s = max(0, min(s, max(0, len(midi) - win)))
    sec = dict(_window(midi, s, win), candidates=old["candidates"], chosen_by_user=True, rule=RULE)
    cut_clip(song_folder / "original.wav", song_folder / "section_clip.wav", sec["start_s"], sec["end_s"])
    _write(js, sec)
    return sec
