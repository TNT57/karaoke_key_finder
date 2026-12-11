"""Check the brief's Method A / Method B on simple synthetic pitch curves (no audio needed)."""
import numpy as np

FPS = 100  # 1 frame = 10 ms
rng = np.random.default_rng(1)


def fold(x):
    """Fold semitones into -6..+5 (brief's formula)."""
    return ((np.round(x).astype(int) + 6) % 12) - 6


def curve(notes, sec=1.0):
    y = np.concatenate([np.full(int(sec * FPS), n, float) for n in notes])
    return y + 0.3 * np.sin(2 * np.pi * 5.5 * np.arange(len(y)) / FPS)  # vibrato


def method_a(singer, user):
    return fold(np.nanmedian(user) - np.nanmedian(singer))


def method_b(singer, user):
    def hist(m):
        m = m[~np.isnan(m)]
        h = np.bincount(np.round(m).astype(int) % 12, minlength=12).astype(float)
        return h / np.linalg.norm(h)
    hs, hu = hist(singer), hist(user)
    scores = [hs @ np.roll(hu, -k) for k in range(12)]  # user rotated back by k
    best = int(np.argmax(scores))
    return ((best + 6) % 12) - 6, scores


def method_aligned(singer, user, max_lag=50):
    """Frame-by-frame difference, searching for the user's delay (0..500 ms)."""
    best = None
    for lag in range(0, max_lag + 1):
        u = user[lag:]; s = singer[: len(u)]
        ok = ~np.isnan(u) & ~np.isnan(s)
        if ok.sum() < 100:
            continue
        d = u[ok] - s[ok]
        d = (d + 6) % 12 - 6  # fold every frame
        spread = np.median(np.abs(d - np.median(d)))
        if best is None or spread < best[0]:
            best = (spread, int(np.round(np.median(d))), lag)
    return best[1], best[2]


# Singer's 15 s section: lower pre-chorus (7 s) then high chorus (8 s)
singer = curve([57, 59, 60, 62, 60, 59, 57] + [64, 67, 69, 67, 69, 71, 69, 67])

print("Case 1: man sings PERFECTLY in key, one octave lower, but only the chorus (2nd half),")
print("        and 200 ms late. Correct answer = 0\n")
user = singer - 12 + rng.normal(0, 0.15, len(singer))
user[: 7 * FPS] = np.nan                      # missed the first phrase
user = np.concatenate([np.full(20, np.nan), user])[: len(singer)]  # 200 ms late
b, scores = method_b(singer, user)
print(f"  Method A (median difference): {method_a(singer, user):+d}")
print(f"  Method B (histogram):         {b:+d}")
print(f"  Time-aligned method:          {method_aligned(singer, user)[0]:+d} (found delay {method_aligned(singer, user)[1]*10} ms)")

print("\nCase 2: pentatonic melody (common in Vpop). How similar is the histogram")
print("        when rotated by a 4th/5th? (1.00 = identical, so easy to confuse)\n")
penta = curve([60, 62, 64, 67, 69, 67, 64, 62, 60, 69, 67, 64, 62, 60, 62])
_, scores = method_b(penta, penta)
for k in [0, 5, 7, 2]:
    print(f"  rotation {k:>2} semitones: similarity {scores[k]:.2f}")
