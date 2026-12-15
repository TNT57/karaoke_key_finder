"""Fake singers for the brain tests (no audio): pitch curves in MIDI, 100 frames per second."""
import numpy as np

FPS = 100

# Vpop-like pentatonic chorus (MIDI note, seconds)
PENTA = [(64, .5), (67, .5), (69, 1), (67, .5), (64, .5), (62, 1), (64, .5), (67, .5),
         (69, .5), (72, 1), (69, .5), (67, .5), (64, 1), (67, .5), (69, .5), (72, .5),
         (74, 1), (72, .5), (69, .5), (67, 1), (64, .5), (62, .5), (64, 1.5)]
# Diatonic ballad chorus
BALLAD = [(62, .5), (64, .5), (65, 1), (67, .5), (69, 1.5), (67, .5), (65, .5), (64, 1),
          (65, .5), (67, .5), (69, .5), (70, 1), (72, 1.5), (70, .5), (69, .5), (67, 1),
          (65, .5), (64, .5), (62, 1.5)]
# A different song (for "wrong song" cases)
OTHER = [(60, 1), (62, .5), (63, .5), (65, 1), (67, 1), (68, .5), (70, .5), (72, 1),
         (70, .5), (68, .5), (67, 1), (65, 1), (63, .5), (62, .5), (60, 1.5)]


def random_melody(rng, n=22, lo=57, hi=76):
    """Random-walk melody on a major scale."""
    scale = np.array([0, 2, 4, 5, 7, 9, 11])
    root = int(rng.integers(55, 62))
    notes = np.concatenate([root + scale + 12 * o for o in range(-1, 3)])
    notes = notes[(notes >= lo) & (notes <= hi)]
    i = len(notes) // 2
    out = []
    for _ in range(n):
        i = int(np.clip(i + rng.choice([-2, -1, -1, 0, 1, 1, 2]), 0, len(notes) - 1))
        out.append((int(notes[i]), float(rng.choice([.25, .5, .5, 1, 1.5]))))
    return out


def render(rng, notes, tempo=1.0, jitter=0.0, drift=0.0, note_err=0.0, gaps=False):
    """Pitch curve with vibrato, tempo change, timing jitter, drift (going flat), note errors."""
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
    y = y + 0.3 * np.sin(2 * np.pi * 5.5 * t)
    y = y - drift * np.linspace(0, 1, len(y))
    return y


def singer_curve(rng, melody):
    """Singer section with 5 s of silence margin on each side (like section.singer_part)."""
    pad = np.full(5 * FPS, np.nan)
    return np.concatenate([pad, render(rng, melody), pad])


def fake_user(rng, melody, octave_jumps=True):
    """A user singing alone: random key, tempo 0.8–1.2x, drift, partial singing, octave jumps.
    Returns (true_shift in -6..+5, pitch curve)."""
    true = int(rng.integers(-6, 6))
    octave = int(rng.choice([0, -12, 12], p=[.5, .4, .1]))
    start = int(rng.integers(0, max(1, len(melody) // 3)))
    end = len(melody) - int(rng.integers(0, max(1, len(melody) // 5)))
    part = [(n + true + octave, d) for n, d in melody[start:end]]
    u = render(rng, part, tempo=rng.uniform(0.8, 1.2), jitter=0.25,
               drift=rng.uniform(0, 0.8), note_err=0.3, gaps=True)
    if octave_jumps and rng.random() < 0.3:  # part of the phrase jumps one octave
        a = int(rng.integers(0, len(u) // 2))
        b = a + int(rng.integers(len(u) // 6, len(u) // 3))
        u[a:b] += rng.choice([-12, 12])
    u = u + rng.normal(0, 0.15, len(u))
    # start late: a bit of silence before singing
    u = np.concatenate([np.full(int(rng.integers(0, 150)), np.nan), u])
    return true, u
