"""Which lyrics version fits THIS recording? (Nathan 2026-12-15: all lines with the repeats, one tap for the whole song.)

Fan-made lyrics come in many versions of the same song: some leave out the last chorus, some belong to a release with
a longer or shorter instrumental break. Both force the user to tap again in the middle of the song. Two checks
against the singer's notes (singer_pitch.npz):

1. `fit`: slide the lines over the singing. Score = how much of the singing has a line AND how many lines are sung.
2. `find_steps`: a repeated chorus has the same melody. If the two choruses are further apart in the recording than in
   the lyrics, the break between them has another length -> move all lines after the break.

The start offset found here is only a hint (the user still taps once): on dense songs it can be some seconds wrong.
"""
from difflib import SequenceMatcher

import numpy as np

from .compare import circ
from .pitch import FPS

GRID = 10                  # singing yes/no per 0.1 s
MEL = 20                   # melody frames per second
OFFSETS = np.arange(-60, 90.1, 0.5)
MIN_LINES = 5              # a repeat must have this many lines to move other lines
MAX_STEP_S = 20.0          # wider finds another chorus instead of the right one
MIN_STEP_S = 1.0
MAX_COST, MIN_CLEAR = 0.80, 0.30   # melody distance in semitones: good match, and clearly better than any other place
MAX_LOSS = 0.02            # moving lines must not make the lines cover the singing worse
MAX_LINE_S = 12.0          # a line is sung until the next one, at most this long (slow ballads: ~10 s per line)
INTRO_GAP_S, INTRO_GAIN = 8.0, 0.01


def singing(midi: np.ndarray) -> np.ndarray:
    k = FPS // GRID
    n = len(midi) // k
    return np.isfinite(midi[:n * k]).reshape(n, k).mean(1) > 0.5


def moved(lines: list[dict], steps: list[dict]) -> list[float]:
    """Line times after the steps ({"line": first moved line, "add": seconds})."""
    return [x["t"] + sum(s["add"] for s in steps if i >= s["line"]) for i, x in enumerate(lines)]


def fit(lines: list[dict], sung: np.ndarray, steps: list[dict] = ()) -> tuple[float, float]:
    """-> (score 0..1, offset in seconds: time in the recording = line time + offset)."""
    t = moved(lines, list(steps))
    spans = []
    for i, x in enumerate(lines):
        if x["text"]:
            nxt = t[i + 1] if i + 1 < len(t) else t[i] + 6
            spans.append((t[i], min(max(nxt, t[i]), t[i] + MAX_LINE_S)))
    if not spans or not sung.any():
        return 0.0, 0.0
    a, b = np.array(spans).T
    n, total = len(sung), int(sung.sum())
    cum = np.concatenate([[0], np.cumsum(sung)])
    ia = np.round((a[None] + OFFSETS[:, None]) * GRID).astype(int)
    ib = np.round((b[None] + OFFSETS[:, None]) * GRID).astype(int)
    hit = (cum[np.clip(ib, 0, n)] - cum[np.clip(ia, 0, n)]).sum(1)      # spans never overlap
    recall, precision = hit / total, hit / np.maximum((ib - ia).sum(1), 1)
    f = 2 * precision * recall / np.maximum(precision + recall, 1e-9)
    k = int(np.argmax(f))
    return float(f[k]), float(OFFSETS[k])


def repeats(lines: list[dict], fold) -> list[tuple[int, int, int]]:
    """Runs of the same lines: (first line, first line of the repeat, number of lines)."""
    k = [fold(x["text"]) for x in lines]

    def same(a, b):
        return bool(a) and (a == b or SequenceMatcher(None, a, b).ratio() > 0.85)
    used, out = set(), []
    for i in range(len(k)):
        for j in range(i + MIN_LINES, len(k)):
            if (i, j) in used:
                continue
            n = 0
            while j + n < len(k) and i + n < j and same(k[i + n], k[j + n]):
                used.add((i + n, j + n))
                n += 1
            if n >= MIN_LINES:
                out.append((i, j, n))
    return out


def _late(mel: np.ndarray, t: list[float], off: float, rep: tuple[int, int, int]) -> float | None:
    """How many seconds later (+) the repeat is sung than the lyrics say. None = not clear."""
    i, j, n = rep
    a = max(0.0, t[i] + off - 3)
    b = min(t[i + n - 1] + off + 5, t[j] + off - 1)
    first = mel[int(a * MEL):int(b * MEL)]
    have = np.isfinite(first)
    if have.sum() < 5 * MEL:
        return None
    start = int(round((a + t[j] - t[i]) * MEL))
    res = []
    for e in range(int(-MAX_STEP_S * MEL), int(MAX_STEP_S * MEL) + 1):
        s = start + e
        if s < 0 or s + len(first) > len(mel):
            continue
        second = mel[s:s + len(first)]
        ok = have & np.isfinite(second)
        if ok.sum() < 0.35 * have.sum():
            continue
        d = circ(second[ok] - first[ok])
        d = circ(d - round(float(np.median(d))))                       # the last chorus is sometimes a key higher
        res.append((float(np.minimum(np.abs(d), 2).mean()), e / MEL))
    if not res:
        return None
    cost, e = min(res)
    other = min((c for c, x in res if abs(x - e) > 1.5), default=2.0)
    return e if cost < MAX_COST and other - cost > MIN_CLEAR else None


def drop_unsung_intro(lines: list[dict], sung: np.ndarray, fold) -> list[dict]:
    """Some releases open with a few chorus lines that this recording does not have. Leave them out when the rest
    then fits better (only lines that come again later, so no words are lost)."""
    for k in range(1, min(6, len(lines))):
        if lines[k]["t"] - lines[k - 1]["t"] < INTRO_GAP_S:
            continue
        later = {fold(x["text"]) for x in lines[k:]}
        if all(not x["text"] or fold(x["text"]) in later for x in lines[:k]) \
                and fit(lines[k:], sung)[0] > fit(lines, sung)[0] + INTRO_GAIN:
            return lines[k:]
        break
    return lines


def repeats_agree(lines: list[dict], midi: np.ndarray, off: float, steps: list[dict], fold) -> bool:
    """True = the melody shows that the repeats come when the lyrics say (so one tap holds for the whole song)."""
    t, mel = moved(lines, steps), midi[::FPS // MEL]
    late = [x for x in (_late(mel, t, off, r) for r in repeats(lines, fold)) if x is not None]
    return bool(late) and all(abs(x) < MIN_STEP_S for x in late)


def find_steps(lines: list[dict], midi: np.ndarray, fold) -> list[dict]:
    """Breaks that have another length in this recording. [] = the lyrics times fit, or it is not sure."""
    sung, mel = singing(midi), midi[::FPS // MEL]
    before, off = fit(lines, sung)
    reps = sorted(repeats(lines, fold), key=lambda r: r[1])
    steps: list[dict] = []
    for r in reps:
        late = _late(mel, moved(lines, steps), off, r)
        if late is None or abs(late) < MIN_STEP_S:
            continue
        i, j, n = r
        gaps = [(lines[k + 1]["t"] - lines[k]["t"], k + 1) for k in range(i + n - 1, j)]
        steps.append({"line": max(gaps)[1], "add": round(late, 2)})
    if not steps:
        return []
    after, off2 = fit(lines, sung, steps)
    t = moved(lines, steps)
    if any(b < a for a, b in zip(t, t[1:])) or after < before - MAX_LOSS:
        return []
    check = [x for x in (_late(mel, t, off2, r) for r in reps) if x is not None]
    return steps if check and all(abs(x) < MIN_STEP_S for x in check) else []
