"""Step 8 — the BRAIN: compare singer vs user -> key shift in semitones + confidence.

The user sings ALONE (no music): different tempo and timing, may start late or stop early,
may drift, may sing one octave lower. So we ignore timing and octave:

Main method — "DTW + try all 12 shifts" (transposition-invariant subsequence DTW):
  for k in -6..+5:  C[i, j] = min(|circ(user[i] - singer[j] - k)|, 2)
                    D, wp = dtw(C, subseq=True)     # whole user ~ any part of the singer
                    score_k = min(D[-1, :]) / len(wp)
  shift = argmin score_k   (always in -6..+5, octave folding built in)

Confidence (all must pass, else "please sing again"):
  - enough singing heard
  - best score low enough (sang the right part, roughly in tune)
  - clear winner (gap between best and 2nd best)
  - Method B (pitch-class histogram) agrees within ±1 semitone, measured circularly
"""
import warnings

import numpy as np

SHIFTS = np.arange(-6, 6)       # -6 .. +5
DOWN = 5                        # 10 ms -> 50 ms frames
CAP = 2.0                       # cost cap (ignore glitches)

# Confidence thresholds — calibrated on simulated singers (2026-12-11, see CLAUDE.md section 9):
# good singers' best score <= 0.47 (99th pct 0.42); wrong song / random notes mostly > 0.5.
# Re-check on Nathan's real recordings (Phase 1 real test).
MIN_USER_VOICED_S = 3.0
MAX_BEST_SCORE = 0.55
MIN_GAP = 0.12
MAX_B_DISAGREE = 1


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


def align_user(s50: np.ndarray, s_idx: np.ndarray, u50: np.ndarray, k: int, fps: int = 100) -> list:
    """For the chosen shift k, follow the DTW path and put the user's notes on the singer's timeline,
    moved into the singer's key (user - k) and folded to the singer's octave.
    Returns [[seconds from the start of the singer array, midi], ...] — one point per singer frame.
    If the notes sit on the singer's line, the shift is right (a visual check of the result)."""
    import librosa
    C = np.minimum(np.abs(circ(u50[:, None] - s50[None, :] - k)), CAP)
    _, wp = librosa.sequence.dtw(C=C, subseq=True)
    if C.shape[0] > C.shape[1]:
        # librosa 1.0.1 flips the path's columns when C has more rows than columns (it assumes it
        # transposed C itself, but it does not when C is given). Flip back to (user i, singer j).
        wp = wp[:, ::-1]
    per_j: dict[int, list[float]] = {}
    for i, j in wp[::-1]:
        v = u50[i] - k
        v += 12.0 * np.round((s50[j] - v) / 12.0)          # octave-free: same octave as the singer
        per_j.setdefault(int(j), []).append(float(v))
    return [[round(float(s_idx[j]) * DOWN / fps, 2), round(float(np.median(vs)), 2)]
            for j, vs in sorted(per_j.items())]


def dtw_costs(singer50: np.ndarray, user50: np.ndarray) -> np.ndarray:
    """Score for each shift k in -6..+5 (lower = better fit)."""
    import librosa
    costs = np.empty(len(SHIFTS))
    diff = user50[:, None] - singer50[None, :]
    for idx, k in enumerate(SHIFTS):
        C = np.minimum(np.abs(circ(diff - k)), CAP)
        D, wp = librosa.sequence.dtw(C=C, subseq=True)
        costs[idx] = D[-1, :].min() / len(wp)
    return costs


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
        return {"shift": 0, "confident": False, "best_score": None, "gap": None,
                "method_b_shift": None, "user_voiced_s": round(user_voiced_s, 1),
                "costs": {}, "reasons": ["too_little_singing"], "aligned_user": []}

    costs = dtw_costs(s50, u50)
    order = np.argsort(costs)
    best, second = int(order[0]), int(order[1])
    shift = int(SHIFTS[best])
    gap = float(costs[second] - costs[best])
    b = method_b(singer_midi, user_midi)

    reasons = []
    if user_voiced_s < MIN_USER_VOICED_S:
        reasons.append("too_little_singing")
    if costs[best] > MAX_BEST_SCORE:
        reasons.append("poor_match")           # wrong part, or very out of tune
    if gap < MIN_GAP:
        reasons.append("no_clear_winner")
    if circ_dist(b, shift) > MAX_B_DISAGREE:
        reasons.append("methods_disagree")

    return {
        "shift": shift,
        "confident": not reasons,
        "best_score": round(float(costs[best]), 3),
        "gap": round(gap, 3),
        "method_b_shift": b,
        "user_voiced_s": round(user_voiced_s, 1),
        "costs": {int(k): round(float(c), 3) for k, c in zip(SHIFTS, costs)},
        "reasons": reasons,
        "aligned_user": align_user(s50, s_idx, u50, shift, fps),
    }


REASON_TEXT = {
    "too_little_singing": "I could not hear enough singing. Sing a bit longer and closer to the mic.",
    "poor_match": "Your singing did not match the melody well. Try the same part again.",
    "no_clear_winner": "Two keys fit almost equally well. Please sing again.",
    "methods_disagree": "My two checks did not agree. Please sing again.",
}
