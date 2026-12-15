"""Step 1.8 — measuring an existing karaoke track's key vs the original."""
import numpy as np
import pytest

from pipeline import audio, karaoke_source as ks, shift, song
from pipeline.paths import SONGS_DIR


def test_final_shift_math():
    # Spec example: karaoke video is 4 steps lower (offset -4), Nathan needs -3 -> shift karaoke by +1
    assert ks.final_shift(-3, -4) == 1
    assert ks.final_shift(-3, 0) == -3
    assert ks.final_shift(0, 5) == -5            # Tone Nu track (+5) back to the original key
    assert ks.final_shift(-3, 5) == 4            # circ(-8) = +4 (same key, octave folded)
    assert ks.final_shift(2, 0, tuning_cents=30) == pytest.approx(1.7)   # undo +30 cent re-upload


SONGS = sorted(p.name for p in SONGS_DIR.glob("*") if p.is_dir() and song.is_prepared(p.name)) \
    if SONGS_DIR.exists() else []


@pytest.mark.slow
@pytest.mark.skipif(not SONGS, reason="no prepared songs in data/songs")
def test_measure_shifted_music(tmp_path):
    vid = SONGS[0]
    ref = ks._features(SONGS_DIR / vid / "music.wav")
    y, sr = audio.load(SONGS_DIR / vid / "music.wav")
    for semis in (-4, 5):
        p = tmp_path / f"k{semis}.wav"
        audio.save_wav(p, shift.shift_array(y, sr, semis + 0.2), sr)   # + 20 cents detune
        r = ks.offset_from_features(*ref, *ks._features(p))
        assert r["offset"] == semis, r
        assert 10 <= r["tuning_cents"] <= 30, r
        assert r["warning"] is None, r


@pytest.mark.slow
@pytest.mark.skipif(len(SONGS) < 2, reason="need 2 prepared songs")
def test_different_song_warns():
    ref = ks._features(SONGS_DIR / SONGS[0] / "music.wav")
    other = ks._features(SONGS_DIR / SONGS[1] / "music.wav")
    r = ks.offset_from_features(*ref, *other)
    assert r["warning"] is not None, r


@pytest.mark.slow
@pytest.mark.skipif(len(SONGS) < 2, reason="need 2 prepared songs")
def test_video_lines_up_with_our_music(tmp_path):
    """A karaoke version in another key with a longer intro: the start offset is found. Another song: None."""
    music = SONGS_DIR / SONGS[0] / "music.wav"
    y, sr = audio.load(music)
    p = tmp_path / "karaoke.wav"
    audio.save_wav(p, np.concatenate([np.zeros((int(7.3 * sr), y.shape[1]), np.float32),
                                      shift.shift_array(y, sr, 2)]), sr)
    assert ks.video_offset(music, p) == pytest.approx(7.3, abs=0.08)
    assert ks.video_offset(music, SONGS_DIR / SONGS[1] / "music.wav") is None
