"""Level 3 — real-song tests (slow; use cached songs in data/songs; skipped if none).

For each prepared song: take the singer's own section from vocals.wav, change it with
Rubber Band and use it as the "user":
  shift -3  -> answer -3
  shift -15 -> answer -3   (octave + 3 lower: octave folding works; for a LOW song +9 = octave higher
                            instead, because -15 would go below any human voice and below CREPE's 65 Hz)
  shift +2  -> answer +2
and repeat after time-stretching (0.85x, 1.15x) and cutting the first 3 s (= singing alone).

Run:  ..\\.venv\\Scripts\\python.exe -m pytest tests/test_real_songs.py -v -s
"""
import json

import librosa
import numpy as np
import pytest

from pipeline import audio, pitch, shift, song
from pipeline.compare import circ, compare
from pipeline.paths import SONGS_DIR

SONGS = sorted(p.name for p in SONGS_DIR.glob("*") if p.is_dir() and song.is_prepared(p.name)) \
    if SONGS_DIR.exists() else []
SHIFTS = [(-3, -3), (-15, -3), (2, 2)]
VARIANTS = [("plain", 1.0, 0.0), ("slow_0.85", 0.85, 0.0), ("fast_1.15", 1.15, 0.0), ("cut_3s", 1.0, 3.0)]

pytestmark = [pytest.mark.slow,
              pytest.mark.skipif(len(SONGS) == 0, reason="no prepared songs in data/songs")]


def section_vocals(video_id):
    folder = SONGS_DIR / video_id
    sec = json.loads((folder / "section.json").read_text(encoding="utf-8"))
    y, sr = audio.load(folder / "vocals.wav")
    a, b = int(sec["start_s"] * sr), int(sec["end_s"] * sr)
    return y[a:b].mean(axis=1), sr


LOWEST_HUMAN_MIDI = 40   # E2, about the lowest note a bass sings comfortably


def shifts_for(singer):
    low = float(np.nanpercentile(singer, 5))
    return [(s if s != -15 or low - 15 >= LOWEST_HUMAN_MIDI else 9, e) for s, e in SHIFTS]


@pytest.mark.parametrize("video_id", SONGS)
def test_real_song_shifts(video_id):
    singer = song.singer_part(video_id)
    vox, sr = section_vocals(video_id)
    results, wrong = [], []
    for semis, expected in shifts_for(singer):
        for name, ratio, cut in VARIANTS:
            user = shift.shift_array(vox, sr, semis, time_ratio=ratio)[:, 0]
            user = user[int(cut * sr):]
            user16 = librosa.resample(user, orig_sr=sr, target_sr=pitch.SR).astype(np.float32)
            r = compare(singer, pitch.pitch_from_array(user16))
            results.append((semis, name, r["shift"], r["confident"], r["best_score"], r["gap"], r["method_b_shift"]))
            if r["shift"] != int(circ(expected)):
                wrong.append((semis, name, r["shift"]))
    print(f"\n{video_id}: shift / variant -> answer, confident, score, gap, method B")
    for row in results:
        print("   ", row)
    conf = np.mean([row[3] for row in results])
    print(f"    confident on {conf:.0%} of cases")
    assert not wrong, f"wrong answers: {wrong}"
