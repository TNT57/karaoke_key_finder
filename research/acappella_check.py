"""Simulate a cappella singers (no music) and test 3 ways to measure their key shift.

Each fake singer: random true shift (-6..+5, sometimes + octave), different tempo,
timing jitter, pitch drift (going flat), small note errors, breath gaps,
and sings only part of the 15 s section.
"""
import numpy as np
import librosa

FPS = 100
rng = np.random.default_rng(42)

# Vpop-like pentatonic melody for the singer's 15 s "hard part" (MIDI notes, durations in s)
MELODY = [(64, .5), (67, .5), (69, 1), (67, .5), (64, .5), (62, 1), (64, .5), (67, .5),
          (69, .5), (72, 1), (69, .5), (67, .5), (64, 1), (67, .5), (69, .5), (72, .5),
          (74, 1), (72, .5), (69, .5), (67, 1), (64, .5), (62, .5), (64, 1.5)]


def render(notes, tempo=1.0, jitter=0.0, drift=0.0, note_err=0.0, gaps=False):
    out = []
    for i, (n, d) in enumerate(notes):
        dur = d / tempo * (1 + rng.uniform(-jitter, jitter))
        k = max(3, int(dur * FPS))
        seg = np.full(k, n + rng.normal(0, note_err), float)
        if gaps and i % 6 == 5:
            seg[-int(0.25 * FPS):] = np.nan  # breath
        out.append(seg)
    y = np.concatenate(out)
    t = np.arange(len(y)) / FPS
    y = y + 0.3 * np.sin(2 * np.pi * 5.5 * t)                 # vibrato
    y = y - drift * np.linspace(0, 1, len(y))                  # slowly going flat
    return y


def circ(x):
    return (x + 6) % 12 - 6


def method_a(s, u):
    return int(circ(np.round(np.nanmedian(u) - np.nanmedian(s))))


def method_b(s, u):
    def h(m):
        m = m[~np.isnan(m)]
        v = np.bincount(np.round(m).astype(int) % 12, minlength=12).astype(float)
        return v / np.linalg.norm(v)
    hs, hu = h(s), h(u)
    best = int(np.argmax([hs @ np.roll(hu, -k) for k in range(12)]))
    return int(circ(best))


def down(m, factor=5):
    """10 ms frames -> 50 ms frames, drop silent frames."""
    m = m[: len(m) // factor * factor].reshape(-1, factor)
    m = np.nanmedian(m, axis=1)
    return m[~np.isnan(m)]


def method_dtw(s, u):
    """Try all 12 shifts; for each, stretch timing (subsequence DTW) and measure fit."""
    s2, u2 = down(s), down(u)
    costs = []
    for k in range(-6, 6):
        d = np.abs(circ(u2[:, None] - s2[None, :] - k))   # octave-free distance
        C = np.minimum(d, 2.0)                             # ignore big glitches
        D, wp = librosa.sequence.dtw(C=C, subseq=True)
        costs.append(D[-1, :].min() / len(wp))
    costs = np.array(costs)
    order = np.argsort(costs)
    return int(order[0] - 6), costs[order[1]] - costs[order[0]]


singer = render(MELODY)
results = {"A (median)": [], "B (histogram)": [], "DTW (stretch + try 12 shifts)": []}
N = 300
for _ in range(N):
    true = int(rng.integers(-6, 6))
    octave = int(rng.choice([0, -12, 12], p=[.5, .4, .1]))
    start = int(rng.integers(0, 8))                    # skips the first notes
    end = len(MELODY) - int(rng.integers(0, 5))         # or stops early
    part = [(n + true + octave, d) for n, d in MELODY[start:end]]
    user = render(part, tempo=rng.uniform(0.8, 1.2), jitter=0.25,
                  drift=rng.uniform(0, 0.8), note_err=0.3, gaps=True)
    user = user + rng.normal(0, 0.15, len(user))
    for name, f in zip(results, [method_a, method_b, lambda s, u: method_dtw(s, u)[0]]):
        got = f(singer, user)
        results[name].append(abs(circ(got - true)))

print(f"{N} fake a cappella singers (random key, tempo 0.8-1.2x, drift, partial singing)\n")
print(f"{'method':32s} {'exact':>7s} {'within +-1':>11s}")
for name, err in results.items():
    err = np.array(err)
    print(f"{name:32s} {np.mean(err == 0)*100:6.0f}% {np.mean(err <= 1)*100:10.0f}%")
