"""Voice check: the song's highest / lowest parts, octave misreads, and which keys fit a voice."""
import numpy as np
import pytest

from pipeline import pitch, section, song, voice
from simulate import BALLAD, random_melody, render

FPS, SR = pitch.FPS, pitch.SR
SONG = {"low": 50.0, "high": 66.0}                      # D3 - F#4, 16 steps wide


def sung(exact, confident=True):
    from pipeline.compare import between, circ
    return {"shift": int(circ(round(exact))), "exact": exact, "between": between(exact), "confident": confident}


def test_sung_key_that_fits_is_kept():
    r = voice.fit(SONG, 43, 62, sung(-5))               # fits from -7 to -4
    assert r["verdict"] == "agree" and r["key"] == -5 and r["keys"] == [5, -6, -5, -4]


@pytest.mark.parametrize("exact,key,outside", [(-2, -4, "high"), (2.0, 5, "low")])
def test_sung_key_outside_the_voice_moves_to_the_nearest_that_fits(exact, key, outside):
    r = voice.fit(SONG, 43, 62, sung(exact))
    assert (r["verdict"], r["key"], r["outside"]) == ("move", key, outside)


def test_key_at_the_edge_of_the_voice_also_offers_the_middle():
    r = voice.fit(SONG, 43, 65, sung(-7))               # fits from -7 to -1
    assert r["verdict"] == "agree" and r["key"] == 5 and r["also"] == -4
    assert voice.fit(SONG, 43, 65, sung(-4))["also"] is None


def test_between_two_keys_takes_the_one_that_fits():
    assert voice.fit(SONG, 43, 62, sung(-3.5))["key"] == -4
    assert voice.fit(SONG, 43, 62, sung(-3.5))["verdict"] == "agree"


def test_octave_lower_voice():
    """A man (A2-D4) sings a woman's song (A3-D5): the original key, one octave lower."""
    r = voice.fit({"low": 57.0, "high": 74.0}, 45, 62, sung(0))
    assert r["verdict"] == "agree" and r["key"] == 0 and r["keys"] == [0]


def test_unclear_recording_uses_the_voice_only():
    r = voice.fit(SONG, 43, 62, sung(3, confident=False))
    assert r["verdict"] == "voice_only" and r["key"] in r["keys"]
    assert voice.fit(SONG, 43, 62)["verdict"] == "voice_only"


def test_song_wider_than_the_voice():
    r = voice.fit(SONG, 50, 60, sung(-3))               # voice 10 steps, song 16
    assert r["verdict"] == "too_wide" and r["keys"] == [] and r["missing"] == 6.0
    assert r["key"] == -4                               # high end -6, low end 0: closer to the high end


def test_every_key_fits_a_very_wide_voice():
    r = voice.fit(SONG, 36, 80, sung(1))
    assert sorted(r["keys"]) == list(range(-6, 6)) and r["verdict"] == "agree"


def test_held_note_ignores_the_slide_and_short_blips():
    slide = np.linspace(57, 45, 150)
    hold = 45 + 0.4 * np.sin(np.linspace(0, 40, 150))
    blip = np.full(20, 38.0)
    midi = np.concatenate([slide, hold, [np.nan] * 20, blip])
    assert abs(voice.held_note(midi, "low") - 45) < 0.5
    assert voice.held_note(slide, "low") is None
    assert voice.held_note(np.linspace(57, 45, 300), "low") is None       # a slow slide is not a held note


def test_lowest_part_is_the_mirror_of_the_hardest():
    midi = np.full(90 * FPS, 60.0)
    midi[20 * FPS:35 * FPS] = 50
    midi[60 * FPS:75 * FPS] = 70
    assert section.lowest_part(midi)["start_s"] == 20
    assert section.find_section(midi)["start_s"] == 60


def _tone(m, s, harmonics=(1, .5, .3)):
    t = np.arange(int(s * SR)) / SR
    f = 440 * 2 ** ((m - 69) / 12)
    return sum(a * np.sin(2 * np.pi * f * (i + 1) * t) for i, a in enumerate(harmonics)) * 0.2


def test_fix_octaves_moves_a_misread_note_and_keeps_a_real_high_note():
    y = np.concatenate([_tone(60, 3), _tone(67, 1), _tone(60, 3), _tone(72, 1), _tone(60, 3)]).astype(np.float32)
    midi = np.full(pitch.n_frames(len(y)), 60.0, np.float32)
    midi[302:398] = 67 + 12                             # misread: really 67
    midi[702:798] = 72                                  # really high
    out = pitch.fix_octaves(midi, y)
    assert np.allclose(out[302:398], 67) and np.allclose(out[702:798], 72)
    assert midi[350] == 79                              # the input is not changed


def test_find_key_looks_in_the_whole_song_when_the_user_sings_another_part():
    rng = np.random.default_rng(4)
    verse, offered = render(rng, BALLAD), render(rng, random_melody(rng, 30))
    midi = np.concatenate([verse, np.full(1500, np.nan), offered])
    start = (len(verse) + 1500) / FPS
    sec = {"start_s": start, "end_s": start + 15}
    user = render(rng, [(n - 2, d) for n, d in BALLAD], tempo=1.1)
    r, where = song.find_key(midi, sec, user)
    assert r["confident"] and r["shift"] == -2 and where["start_s"] < len(verse) / FPS
    same, where = song.find_key(midi, sec, offered[:1400] + 3)
    assert same["confident"] and same["shift"] == 3 and where is sec
