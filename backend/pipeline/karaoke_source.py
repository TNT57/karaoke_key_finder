"""Step 1.8 — use an existing karaoke track from YouTube instead of the separated music.

The karaoke track may be in a different key (Tone Nam / Tone Nữ / hạ tone), with a different
intro or tempo. We MEASURE its key against the original's music.wav (never trust the title):
  1. Estimate each track's tuning (re-uploads are sometimes pitched slightly) and compute
     chroma (12-note harmony profile) with that tuning.
  2. Optimal transposition index: rotate the karaoke track's average chroma 12 ways;
     keep the best 3 rotations.
  3. Confirm with DTW on the chroma sequences (handles different intro / tempo);
     best rotation = karaoke_offset. Similarity = 1 - mean cosine distance on the path.
Final shift for the karaoke track = circ(user_shift - karaoke_offset - tuning difference).
"""
import json
import os
from pathlib import Path

import numpy as np

from . import download, shift
from .compare import circ
from .paths import song_dir

SR = 22050
HOP = 2048
POOL = 10                  # chroma frames per DTW frame (~0.93 s)
# Below -> "may be a different song or arrangement". Calibrated 2026-12-11 on real YouTube tracks:
# karaoke beats of the same song 0.92–0.99, acoustic re-arrangements 0.74–0.77, wrong songs 0.75–0.82.
MIN_SIMILARITY = 0.85
WARNING = "This may be a different song or arrangement — the key result may be wrong."


def _features(wav: Path):
    import librosa
    y, _ = librosa.load(str(wav), sr=SR, mono=True)
    yh = librosa.effects.harmonic(y, margin=2.0)   # drums out, harmony in
    tuning = float(librosa.estimate_tuning(y=yh, sr=SR, bins_per_octave=12))
    chroma = librosa.feature.chroma_cqt(y=yh, sr=SR, hop_length=HOP, tuning=tuning, bins_per_octave=36)
    return chroma, tuning


def _pool(chroma: np.ndarray) -> np.ndarray:
    n = chroma.shape[1] // POOL * POOL
    c = chroma[:, :n].reshape(12, -1, POOL).mean(axis=2)
    energy = c.sum(axis=0)
    c = c[:, energy > 0.05 * np.percentile(energy, 95)]          # drop silence
    return c / (np.linalg.norm(c, axis=0, keepdims=True) + 1e-9)


def offset_from_features(ref_chroma, ref_tuning, kar_chroma, kar_tuning) -> dict:
    import librosa
    prof_r = ref_chroma.mean(axis=1)
    prof_k = kar_chroma.mean(axis=1)
    prof_r /= np.linalg.norm(prof_r) + 1e-9
    prof_k /= np.linalg.norm(prof_k) + 1e-9
    # karaoke = original + k  ->  kar[(p + k) % 12] ~ ref[p]  ->  roll kar back by k
    oti = np.array([prof_r @ np.roll(prof_k, -k) for k in range(12)])
    cands = list(np.argsort(oti)[::-1][:3])
    R, K = _pool(ref_chroma), _pool(kar_chroma)
    best = None
    for k in cands:
        Kr = np.roll(K, -k, axis=0)
        C = 1.0 - R.T @ Kr                                    # cosine distance
        D, wp = librosa.sequence.dtw(C=C)
        cost = D[-1, -1] / len(wp)
        if best is None or cost < best[1]:
            best = (int(k), float(cost))
    k, cost = best
    offset = int(circ(k))
    tuning_diff = kar_tuning - ref_tuning                     # semitones (fraction of a bin)
    similarity = round(1.0 - cost, 3)
    return _with_warning({"offset": offset, "tuning_cents": round(tuning_diff * 100, 1),
                          "similarity": similarity, "oti_scores": [round(float(x), 3) for x in oti]})


MIN_LINE_UP = 0.3          # measured 2026-12-15 on 7 karaoke videos: same arrangement 0.56–0.96, acoustic 0.02–0.03


def video_offset(music_wav: Path, karaoke_wav: Path) -> float | None:
    """Seconds to add to the separated music's time to get the karaoke video's time, so the video can run
    with our music. None = another arrangement: the two cannot run together.
    Compares the drum hits (no key in them). Every 20 s window votes for every start offset up to 60 s; one
    window alone may prefer the wrong chorus, all windows together do not."""
    import librosa
    from scipy.signal import fftconvolve
    hop = 220                                                      # ~10 ms
    fps = SR / hop

    def hits(p):
        y, _ = librosa.load(str(p), sr=SR, mono=True)
        return librosa.onset.onset_strength(y=y, sr=SR, hop_length=hop)

    a, b = hits(music_wav), hits(karaoke_wav)
    w, reach = int(20 * fps), int(60 * fps)
    votes, n = np.zeros(2 * reach + 1), 0
    if len(b) <= w:
        return None
    sums, squares = np.cumsum(np.r_[0, b]), np.cumsum(np.r_[0, b * b])
    s = sums[w:] - sums[:-w]
    spread = np.maximum(squares[w:] - squares[:-w] - s * s / w, 1e-6)
    for start in range(0, len(a) - w, w // 2):
        x = a[start:start + w] - a[start:start + w].mean()
        match = fftconvolve(b, x[::-1], mode="valid") / np.sqrt(spread * max(float(x @ x), 1e-6))
        at = np.arange(-reach, reach + 1) + start
        ok = (at >= 0) & (at < len(match))
        votes[ok] += match[at[ok]]
        n += 1
    if not n or votes.max() / n < MIN_LINE_UP:
        return None
    return round(float((votes.argmax() - reach) / fps), 3)


def _with_warning(r: dict) -> dict:
    r["warning"] = WARNING if r["similarity"] < MIN_SIMILARITY else None
    return r


def _cached(video_id: str, karaoke_id: str) -> dict | None:
    cache = song_dir(video_id) / f"karaoke_source_{karaoke_id}.json"
    return json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else None


def is_measured(video_id: str, karaoke_id: str) -> bool:
    return "video_offset" in (_cached(video_id, karaoke_id) or {})      # older files do not have it


def measure(video_id: str, karaoke_id: str) -> dict:
    """Download the karaoke video's sound; measure its key and its start against the original song (cached)."""
    folder = song_dir(video_id)
    r = _cached(video_id, karaoke_id)
    if r and "video_offset" in r:
        return _with_warning(r)
    music = folder / "music.wav"
    if not music.exists():
        raise RuntimeError("Prepare the original song first (music.wav missing).")
    kar_wav = download.download(karaoke_id)
    if not r:
        ref_c, ref_t = _features(music)
        kar_c, kar_t = _features(kar_wav)
        r = offset_from_features(ref_c, ref_t, kar_c, kar_t)
        r["karaoke_id"] = karaoke_id
    r["video_offset"] = video_offset(music, kar_wav)
    tmp = folder / f"karaoke_source_{karaoke_id}.part.json"
    tmp.write_text(json.dumps(r, indent=2), encoding="utf-8")
    os.replace(tmp, folder / f"karaoke_source_{karaoke_id}.json")
    return _with_warning(r)


def final_shift(user_shift: int, offset: int, tuning_cents: float = 0.0) -> float:
    """Shift to apply to the karaoke track so it ends up at user_shift vs the original."""
    return float(circ(user_shift - offset - tuning_cents / 100.0))


def karaoke(video_id: str, karaoke_id: str, user_shift: int) -> tuple[Path, float]:
    r = measure(video_id, karaoke_id)
    s = final_shift(user_shift, r["offset"], r["tuning_cents"])
    src = song_dir(karaoke_id) / "original.wav"
    dst = song_dir(video_id) / shift.karaoke_name(user_shift, f"ks_{karaoke_id}")
    return shift.shift_file(src, s, dst), s
