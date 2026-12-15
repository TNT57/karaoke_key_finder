"""Step 8 — the BRAIN: compare singer vs user -> key shift in semitones + confidence.

The user sings ALONE (no music): different tempo and timing, may start late or stop early,
may drift, may sing one octave lower, and often sits BETWEEN two keys. So:

Main method — transposition-invariant subsequence DTW:
  for k in -6..+5.5 (half steps):  C[i, j] = min(|circ(user[i] - singer[j] - k)|, 2)
                                   D, wp = dtw(C, subseq=True)   # whole user ~ any part of the singer
                                   score_k = min(D[-1, :]) / len(wp)
  best k, moved by the median leftover along the path -> "exact" (e.g. -5.5)
  shift = the whole step next to it that fits best (always -6..+5, octave folding built in)

Where: first the part the app offered. If that is not convincing, the whole song: people often sing
another verse than the one they heard (locate()).

Confidence (all must pass, else "please sing again"):
  - enough singing heard
  - best score low enough (sang this song, roughly in tune)
  - clear winner: the gap to the best key that is NOT a neighbour (>= 1.5 steps away). A neighbour is
    no rival: somebody between -5 and -6 fits both.
Method B (pitch-class histogram) is still reported, but no longer decides: it cannot see half steps and
did not agree on a real recording that was right (2026-12-15).
"""
import warnings

import numpy as np

DOWN = 5                        # 10 ms -> 50 ms frames
CAP = 2.0                       # cost cap (ignore glitches)

# Confidence limits, set on 2026-12-15 with 4 real recordings: against the right song (3 of 4 pass) and against
# 61 wrong songs (none passes; the closest had score 0.403 with gap < 0.12). Few voices so far: re-check with more.
MIN_USER_VOICED_S = 3.0
MAX_BEST_SCORE = 0.42
MIN_GAP = 0.12
NEIGHBOUR = 1.5                 # keys closer than this are the same answer, not a rival
GRID = np.arange(-6, 6, 0.5)    # keys to try
TIE = (0.35, 0.65)              # this far above a whole step = "between two keys"
LOCATE_MARGIN_S = 5


def circ(x):
    """Octave-free signed distance in semitones: maps to [-6, 6)."""
    return (np.asarray(x, dtype=float) + 6.0) % 12.0 - 6.0


def circ_dist(a, b):
    """Circular distance between two shifts: +5 and -6 are 1 apart."""
    return np.abs(circ(np.asarray(a, float) - np.asarray(b, float)))


def blocks(midi: np.ndarray, factor: int = DOWN) -> np.ndarray:
    """10 ms frames -> blocks of `factor` frames (median). Silent blocks stay NaN."""
    midi = np.asarray(midi, dtype=float)
    n = len(midi) // factor * factor
    if n == 0:
        return np.array([])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN blocks -> NaN (silent)
        return np.nanmedian(midi[:n].reshape(-1, factor), axis=1)


def _voiced_blocks(midi: np.ndarray, factor: int = DOWN) -> tuple[np.ndarray, np.ndarray]:
    """50 ms frames with silence dropped, plus each kept frame's block index (for timing)."""
    m = blocks(midi, factor)
    idx = np.flatnonzero(np.isfinite(m))
    return m[idx], idx


def downsample(midi: np.ndarray, factor: int = DOWN) -> np.ndarray:
    """10 ms frames -> 50 ms frames (median), drop silent frames."""
    return _voiced_blocks(midi, factor)[0]


def align_user(s50: np.ndarray, s_idx: np.ndarray, u50: np.ndarray, k: float, fps: int = 100) -> list:
    """For the found key k, follow the DTW path and put the user's notes on the singer's timeline,
    moved into the singer's key (user - k) and folded to the singer's octave.
    Returns [[seconds from the start of the singer array, midi], ...] — one point per singer frame.
    If the notes sit on the singer's line, the key is right (a visual check of the result)."""
    _, wp = _dtw(u50, s50, k)
    per_j: dict[int, list[float]] = {}
    for i, j in wp[::-1]:
        v = u50[i] - k
        v += 12.0 * np.round((s50[j] - v) / 12.0)          # octave-free: same octave as the singer
        per_j.setdefault(int(j), []).append(float(v))
    return [[round(float(s_idx[j]) * DOWN / fps, 2), round(float(np.median(vs)), 2)]
            for j, vs in sorted(per_j.items())]


def _dtw(u50: np.ndarray, s50: np.ndarray, k: float) -> tuple[float, np.ndarray]:
    """(score, path) for shift k. path rows = (user i, singer j)."""
    import librosa
    C = np.minimum(np.abs(circ(u50[:, None] - s50[None, :] - k)), CAP)
    D, wp = librosa.sequence.dtw(C=C, subseq=True)
    if C.shape[0] > C.shape[1]:
        # librosa 1.0.1 flips the path's columns when C has more rows than columns (it assumes it
        # transposed C itself, but it does not when C is given). Flip back to (user i, singer j).
        wp = wp[:, ::-1]
    return float(D[-1, :].min() / len(wp)), wp


def match(s50: np.ndarray, u50: np.ndarray) -> dict:
    """Best key (also between two whole steps) for the user's notes against these singer notes."""
    costs = np.array([_dtw(u50, s50, k)[0] for k in GRID])
    exact = float(GRID[costs.argmin()])
    score, wp = _dtw(u50, s50, exact)
    for _ in range(2):                                  # fine tuning: the median leftover along the path
        left = circ(u50[wp[:, 0]] - s50[wp[:, 1]] - exact)
        near = np.abs(left) < 1
        if near.sum() < 10:
            break
        k = float(circ(exact + np.median(left[near])))
        new_score, new_wp = _dtw(u50, s50, k)
        if new_score >= score:
            break
        exact, score, wp = k, new_score, new_wp
    whole = {int(k): float(c) for k, c in zip(GRID, costs) if k == int(k)}
    shift = min((int(circ(np.floor(exact))), int(circ(np.ceil(exact)))), key=lambda k: whole[k])
    rivals = costs[circ_dist(GRID, exact) >= NEIGHBOUR]
    return {"shift": shift, "exact": exact, "score": score, "gap": float(rivals.min() - score),
            "costs": whole, "span": (int(wp[:, 1].min()), int(wp[:, 1].max()))}


def between(exact: float) -> list[int] | None:
    """[lower, upper] when the user sang about halfway between two keys (both are right), else None."""
    low = np.floor(exact)
    return [int(circ(low)), int(circ(low + 1))] if TIE[0] <= exact - low <= TIE[1] else None


def locate(song_midi: np.ndarray, user_midi: np.ndarray, fps: int = 100) -> tuple[int, int]:
    """Where in the WHOLE song did the user sing? (start, end) frames with a margin.
    Only the place is used: a song that goes up a key at the end fits two keys, so the key is measured
    again at the place itself."""
    s50, idx = _voiced_blocks(song_midi)
    a, b = match(s50, downsample(user_midi))["span"]
    m = LOCATE_MARGIN_S * fps
    return max(0, int(idx[a]) * DOWN - m), min(len(song_midi), (int(idx[b]) + 1) * DOWN + m)


def method_b(singer: np.ndarray, user: np.ndarray) -> int:
    """Backup check: 12-bin pitch-class histograms, best rotation = shift."""
    def hist(m):
        m = m[np.isfinite(m)]
        h = np.bincount(np.round(m).astype(int) % 12, minlength=12).astype(float)
        return h / (np.linalg.norm(h) or 1.0)
    hs, hu = hist(np.asarray(singer, float)), hist(np.asarray(user, float))
    # user = singer + k  ->  hu[(p + k) % 12] ~ hs[p]  ->  roll hu back by k
    scores = [hs @ np.roll(hu, -k) for k in range(12)]
    return int(circ(int(np.argmax(scores))))


def compare(singer_midi: np.ndarray, user_midi: np.ndarray, fps: int = 100) -> dict:
    """singer_midi: singer pitch of the section (+ margin). user_midi: pitch of the recording.
    Both MIDI per 10 ms frame, NaN = silence."""
    singer_midi = np.asarray(singer_midi, float)
    user_midi = np.asarray(user_midi, float)
    user_voiced_s = float(np.isfinite(user_midi).sum()) / fps
    (s50, s_idx), u50 = _voiced_blocks(singer_midi), downsample(user_midi)

    if len(s50) < 20:
        raise ValueError("Singer section has almost no singing — cannot compare.")
    if len(u50) < 10:
        return {"shift": 0, "exact": 0.0, "between": None, "confident": False, "best_score": None, "gap": None,
                "method_b_shift": None, "user_voiced_s": round(user_voiced_s, 1),
                "costs": {}, "reasons": ["too_little_singing"], "aligned_user": []}

    m = match(s50, u50)
    reasons = []
    if user_voiced_s < MIN_USER_VOICED_S:
        reasons.append("too_little_singing")
    if m["score"] > MAX_BEST_SCORE:
        reasons.append("poor_match")           # another song, or very out of tune
    if m["gap"] < MIN_GAP:
        reasons.append("no_clear_winner")

    return {
        "shift": m["shift"],
        "exact": round(m["exact"], 2),
        "between": between(m["exact"]),
        "confident": not reasons,
        "best_score": round(m["score"], 3),
        "gap": round(m["gap"], 3),
        "method_b_shift": method_b(singer_midi, user_midi),
        "user_voiced_s": round(user_voiced_s, 1),
        "costs": {k: round(c, 3) for k, c in m["costs"].items()},
        "reasons": reasons,
        "aligned_user": align_user(s50, s_idx, u50, m["exact"], fps),
    }


REASON_TEXT = {
    "too_little_singing": "I could not hear enough singing. Sing a bit longer and closer to the mic.",
    "poor_match": "Your singing did not match the melody well. Try the same part again.",
    "no_clear_winner": "Two different keys fit almost equally well. Please sing again, a bit longer.",
}
