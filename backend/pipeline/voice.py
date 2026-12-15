"""Voice check: which keys keep the WHOLE song inside this person's voice?

Singing one part alone shows the key a person happened to start in, not always the best one: two takes of the
same song were 3 steps apart (2026-12-15). So, once, the user holds one comfortable low and one comfortable high
note. The app knows the song's lowest and highest notes, so it knows which keys fit both ends.

song_range(folder, midi)  lowest / highest note + where those parts are + a key lift near the end (cached)
held_note(midi, which)    the low or high note from a voice-check recording
fit(...)                  keys that fit, and which one to use together with the key the user sang
"""
import json
import os
from pathlib import Path

import numpy as np

from . import audio
from .compare import circ, circ_dist
from .pitch import FPS, held_notes, note_level
from .section import find_section, lowest_part, note_name

RULE = 1                        # bump when song_range changes: range.json is made again
LOW_SHARE, HIGH_SHARE = 0.02, 0.98
HOLD_S = 0.8                    # a voice-check note must be held this long
STILL = 1.4                     # ... moving less than this many semitones
SLACK = 0.5                     # half a step past the edge still counts as "fits"
MIN_VOICE, MAX_VOICE = 7, 48    # semitones between the low and high note; outside = something went wrong


# ---------------------------------------------------------------- the song
def key_lift(music_wav: Path) -> dict | None:
    """Vpop often moves the last chorus up 1-3 steps. {"steps", "at_s"} or None.
    Compares the harmony of 25 s windows in the second half with the first 60% of the song."""
    import librosa
    y, sr = librosa.load(music_wav, sr=11025, mono=True)
    hop = 2048
    fps = sr / hop
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr, hop_length=hop)
    n = chroma.shape[1]
    if n < 90 * fps:
        return None

    def profile(a, b):
        x = chroma[:, int(a):int(b)].sum(axis=1)
        x = x - x.mean()
        return x / (np.linalg.norm(x) + 1e-9)

    start = profile(0, n * 0.6)
    run: list[tuple[float, int]] = []
    for t in np.arange(n * 0.55, n - 25 * fps, 5 * fps):
        w = profile(t, t + 25 * fps)
        score = [float(start @ np.roll(w, -k)) for k in range(12)]
        k = int(np.argmax(score))
        if k in (1, 2, 3) and score[k] - score[0] >= 0.3 and (not run or run[-1][1] == k):
            run.append((t / fps, k))
        elif len(run) >= 4:
            break
        else:
            run = []
    return {"steps": run[0][1], "at_s": round(float(run[0][0]), 1)} if len(run) >= 4 else None


def song_range(folder: Path, midi: np.ndarray) -> dict:
    folder = Path(folder)
    js = folder / "range.json"
    if js.exists():
        r = json.loads(js.read_text(encoding="utf-8"))
        if r.get("rule") == RULE:
            return r
    notes = held_notes(midi)
    if not notes:
        raise RuntimeError("Could not find held notes in this song.")
    low, high = note_level(notes, LOW_SHARE), note_level(notes, HIGH_SHARE)
    parts = {"low_part": lowest_part(midi), "high_part": find_section(midi)}
    r = {"rule": RULE, "low": round(low, 2), "high": round(high, 2), "low_note": note_name(low),
         "high_note": note_name(high), "lift": key_lift(folder / "music.wav"),
         **{k: {"start_s": p["start_s"], "end_s": p["end_s"]} for k, p in parts.items()}}
    tmp = js.with_name(f"range.{os.getpid()}.part.json")
    tmp.write_text(json.dumps(r, indent=2), encoding="utf-8")
    os.replace(tmp, js)
    return r


# ---------------------------------------------------------------- the person
def held_note(midi: np.ndarray, which: str) -> float | None:
    """The lowest / highest note that stayed still for HOLD_S (vibrato is fine, a slide is not).
    None = nothing was held."""
    n = int(HOLD_S * FPS)
    midi = np.asarray(midi, float)
    if len(midi) < n:
        return None
    w = np.lib.stride_tricks.sliding_window_view(midi, n)[::5]
    w = w[np.isfinite(w).mean(axis=1) >= 0.95]
    if not len(w):
        return None
    still = w[np.nanpercentile(w, 90, axis=1) - np.nanpercentile(w, 10, axis=1) <= STILL]
    if not len(still):
        return None
    notes = np.nanmedian(still, axis=1)
    return float(notes.min() if which == "low" else notes.max())


def fit(song: dict, voice_low: float, voice_high: float, sung: dict | None = None) -> dict:
    """sung = result of compare(). Returns
      keys    the keys that fit, as shown to the user (-6..+5), lowest first; [] when the song is too wide
      key     the key to use
      verdict "agree"       the sung key fits the voice
              "move"        the sung key puts some notes outside the voice -> nearest key that fits
              "voice_only"  the recording was not clear -> the middle of the keys that fit
              "too_wide"    no key fits both ends -> a compromise; high notes count more than low ones
      outside "high" | "low" | None: which end is the problem in the sung key
      also    another key worth trying: the middle of the keys that fit, when "key" is >= 2 steps from it"""
    lowest, highest = voice_low - song["low"], voice_high - song["high"]     # real shifts, octaves included
    sure = bool(sung and sung["confident"])
    if highest + SLACK < lowest - SLACK:
        key = int(circ(round(highest + (lowest - highest) / 3)))
        return {"keys": [], "key": key, "verdict": "too_wide", "outside": None, "also": None,
                "missing": round(lowest - highest, 1)}
    real = [k for k in range(int(np.floor(lowest - SLACK)), int(np.ceil(highest + SLACK)) + 1)
            if lowest - SLACK <= k <= highest + SLACK]
    if not real:                                    # the gap is between two whole steps
        real = [int(round((lowest + highest) / 2))]
    middle = real[len(real) // 2]
    real = sorted(real, key=lambda k: abs(k - middle))[:12]          # 12 keys = every key
    real.sort()
    keys = [int(circ(k)) for k in real]
    out = {"keys": keys, "missing": 0.0, "outside": None, "also": None}

    def also(k):
        return int(circ(middle)) if len(real) < 12 and circ_dist(k, middle) >= 2 else None
    if not sure:
        return {**out, "key": int(circ(middle)), "verdict": "voice_only"}
    for k in [sung["shift"], *(sung.get("between") or [])]:
        if k in keys:
            return {**out, "key": k, "verdict": "agree", "also": also(k)}
    best = min(real, key=lambda k: circ_dist(k, sung["exact"]))
    return {**out, "key": int(circ(best)), "verdict": "move", "also": also(best),
            "outside": "low" if float(circ(best - sung["exact"])) > 0 else "high"}
