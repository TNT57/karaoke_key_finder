"""Level 2 — synthetic audio tests: render voice-like tones -> crepe -> brain.
Plus unit tests for key shift, section finder and YouTube link parsing (no network)."""
import numpy as np
import pytest

from pipeline import pitch, section, shift
from pipeline.compare import circ_dist, compare
from pipeline.download import fmt_duration, parse_video_id
from simulate import BALLAD, PENTA

SR16 = 16000


def voice(notes, sr=SR16, tempo=1.0, vibrato=0.35, start_silence=0.0, seed=0):
    """Voice-like harmonic tone following (midi, seconds) notes, with vibrato and breaths."""
    rng = np.random.default_rng(seed)
    midi = np.concatenate([np.full(int(d / tempo * sr), float(n)) for n, d in notes])
    t = np.arange(len(midi)) / sr
    midi_t = midi + vibrato * np.sin(2 * np.pi * 5.5 * t)
    f0 = 440 * 2 ** ((midi_t - 69) / 12)
    phase = 2 * np.pi * np.cumsum(f0) / sr
    y = sum((0.6 ** k) * np.sin(k * phase) for k in range(1, 9))
    env = np.ones_like(y)
    pos = 0
    for i, (_, d) in enumerate(notes):  # short breath gap every 6 notes
        pos += int(d / tempo * sr)
        if i % 6 == 5:
            env[max(0, pos - int(0.12 * sr)):pos] = 0
    y = y * env / np.abs(y).max() * 0.4 + rng.normal(0, 0.002, len(y))
    y = np.concatenate([np.zeros(int(start_silence * sr)), y])
    return y.astype(np.float32)


@pytest.fixture(scope="module")
def singer_pitch_penta():
    pad = np.zeros(5 * SR16, np.float32)
    return pitch.pitch_from_array(np.concatenate([pad, voice(PENTA), pad]))


def test_crepe_reads_notes_accurately():
    notes = [(57, 1), (60, 1), (64, 1), (67, 1), (72, 1)]
    midi = pitch.pitch_from_array(voice(notes, vibrato=0.0))
    assert len(midi) == 5 * SR16 // pitch.HOP + 1
    for i, (n, _) in enumerate(notes):  # middle 0.6 s of each note
        seg = midi[i * 100 + 20:i * 100 + 80]
        seg = seg[np.isfinite(seg)]
        assert len(seg) > 40
        assert abs(np.median(seg) - n) < 0.25


def test_silence_is_nan():
    y = np.concatenate([np.zeros(2 * SR16, np.float32), voice([(64, 1)])])
    midi = pitch.pitch_from_array(y)
    assert np.isnan(midi[:150]).all()
    assert np.isfinite(midi[220:280]).mean() > 0.9


@pytest.mark.parametrize("k,tempo,octave", [(-3, 1.0, 0), (2, 0.85, 0), (-5, 1.15, -12), (4, 1.0, -12), (0, 0.9, 0)])
def test_synthetic_voice_brain(singer_pitch_penta, k, tempo, octave):
    user_notes = [(n + k + octave, d) for n, d in PENTA[3:-2]]   # partial singing
    user = pitch.pitch_from_array(voice(user_notes, tempo=tempo, start_silence=0.7, seed=k + 10))
    r = compare(singer_pitch_penta, user)
    assert r["shift"] == k, r
    assert r["confident"], r


def test_shift_array_pitch_and_length():
    sr = 44100
    tone = (0.5 * np.sin(2 * np.pi * 440 * np.arange(6 * sr) / sr)).astype(np.float32)
    for k in (3, -5):
        out = shift.shift_array(np.stack([tone, tone], 1), sr, k)
        assert out.shape == (len(tone), 2)
        seg = out[sr:3 * sr, 0]
        spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
        peak = np.argmax(spec) * sr / len(seg)
        assert abs(12 * np.log2(peak / 440) - k) < 0.05


def test_shift_array_long_input_chunks():
    """Longer than one pylibrb call (524,288 samples) -> chunked, same length."""
    sr = 44100
    y = (0.3 * np.sin(2 * np.pi * 330 * np.arange(15 * sr) / sr)).astype(np.float32)
    out = shift.shift_array(y, sr, -2)
    assert out.shape == (len(y), 1)
    assert np.abs(out[-sr:]).max() > 0.1   # the end is not silent


def test_karaoke_name():
    assert shift.karaoke_name(-3) == "karaoke_-3.mp3"
    assert shift.karaoke_name(2) == "karaoke_+2.mp3"
    assert shift.karaoke_name(0) == "karaoke_0.mp3"
    assert shift.karaoke_name(-3, "quick") == "quick_-3.mp3"


def test_find_section_picks_highest_window():
    fps = 100
    low = np.full(60 * fps, 60.0)
    high = np.full(15 * fps, 72.0)
    midi = np.concatenate([low, high, low]).astype(np.float32)
    midi[::7] = np.nan
    sec = section.find_section(midi)
    assert abs(sec["start_s"] - 60) <= 1
    assert sec["high_note"] == "C5"


def test_find_section_skips_sparse_windows():
    fps = 100
    midi = np.full(90 * fps, np.nan, np.float32)
    midi[0:40 * fps] = 62
    midi[50 * fps:52 * fps] = 80          # a short glitch, <40% of any window
    sec = section.find_section(midi)
    assert sec["end_s"] <= 41 + 15


def test_find_candidates_gives_other_high_parts():
    """Top parts, best first, never overlapping; the first one equals find_section."""
    fps = 100
    midi = np.full(120 * fps, 60.0, np.float32)
    midi[20 * fps:35 * fps] = 70          # 2nd highest part
    midi[60 * fps:75 * fps] = 79          # highest (e.g. a wordless ad-lib)
    midi[95 * fps:110 * fps] = 67         # 3rd
    c = section.find_candidates(midi, 3)
    assert [round(x["start_s"]) for x in c] == [60, 20, 95]
    assert c[0] == section.find_section(midi)
    for a in c:
        for b in c:
            assert a is b or abs(a["start_s"] - b["start_s"]) >= 15


def test_parts_need_real_singing_from_the_start():
    """Real test 2026-12-13 (Xin lỗi, Tuấn Ngọc): a talking intro (~41% 'notes') and a part that began with
    5 s of silence were offered. Parts now need >= 50% singing and must start with singing."""
    fps = 100
    midi = np.full(120 * fps, np.nan, np.float32)
    rng = np.random.default_rng(0)
    talk = rng.random(15 * fps) < 0.42                    # talking intro: short bits, highest pitch
    midi[0:15 * fps][talk] = 66
    midi[33 * fps:38 * fps] = np.nan                        # 0:33 window: silence first ...
    midi[38 * fps:50 * fps] = 65                            # ... then a high line
    midi[60 * fps:100 * fps] = 63                           # the real, dense singing
    c = section.find_candidates(midi, 3)
    for part in c:
        a = int(part["start_s"] * fps)
        assert part["voiced_fraction"] >= 0.5
        assert section.lead_silence_s(midi[a:a + 15 * fps]) <= 1.0
    assert not any(part["start_s"] < 15 for part in c)    # never the talking intro
    assert 37 <= c[0]["start_s"] <= 38                      # the high line, at most 1 s before its singing


def test_near_silent_ghost_notes_are_removed(tmp_path):
    """'Vệt nắng cuối trời' 4:13: demucs leftovers 30+ dB below the voice were read as the highest notes.
    Also: a singer_pitch.npz saved before the filter is filtered without running crepe again."""
    from pipeline import audio
    sr, fps = pitch.SR, pitch.FPS
    t = np.arange(10 * sr) / sr
    loud, ghost = 0.3 * np.sin(2 * np.pi * 220 * t), 0.003 * np.sin(2 * np.pi * 440 * t)      # ghost: -40 dB
    soft = 0.03 * np.sin(2 * np.pi * 220 * t)                                                  # soft singing: -20 dB
    y = np.concatenate([loud, ghost, soft]).astype(np.float32)
    midi = np.full(pitch.n_frames(len(y)), 57, np.float32)
    midi[10 * fps:20 * fps] = 69
    in_ghost = slice(int(10.2 * fps), int(19.8 * fps))
    out = pitch.drop_quiet(midi, y)
    assert np.isnan(out[in_ghost]).all()
    assert np.isfinite(out[:int(9.8 * fps)]).all() and np.isfinite(out[int(20.2 * fps):-20]).all()
    assert np.isfinite(midi).all()                                  # the input is not changed
    assert np.isnan(pitch.drop_quiet(np.full(5, np.nan, np.float32), y)).all()

    audio.save_wav(tmp_path / "vocals.wav", np.stack([y, y], 1), sr)
    np.savez_compressed(tmp_path / "singer_pitch.npz", midi=midi, fps=fps, model=pitch.default_model())   # old file
    first = pitch.singer_pitch(tmp_path)
    assert np.isnan(first[in_ghost]).all() and np.isfinite(first[:int(9.8 * fps)]).all()
    with np.load(tmp_path / "singer_pitch.npz") as d:
        assert float(d["gate_db"]) == pitch.QUIET_DB
    np.testing.assert_array_equal(first, pitch.singer_pitch(tmp_path))


def test_old_saved_part_is_redone_but_user_pick_kept(tmp_path):
    import json
    from pipeline import audio
    fps, sr = 100, 8000
    midi = np.full(60 * fps, 60.0, np.float32)
    midi[30 * fps:45 * fps] = 72
    audio.save_wav(tmp_path / "original.wav", np.zeros((60 * sr, 2), np.float32), sr)
    audio.save_wav(tmp_path / "section_clip.wav", np.zeros((15 * sr, 2), np.float32), sr)
    js = tmp_path / "section.json"
    js.write_text(json.dumps({"start_s": 0.0, "end_s": 15.0, "candidates": []}), encoding="utf-8")   # old rule
    assert round(section.make_section(tmp_path, midi)["start_s"]) == 30
    js.write_text(json.dumps({"start_s": 5.0, "end_s": 20.0, "candidates": [], "chosen_by_user": True}),
                  encoding="utf-8")
    kept = section.make_section(tmp_path, midi)
    assert kept["start_s"] == 5.0 and kept["rule"] == section.RULE and kept["candidates"]


def test_choose_section_rewrites_part(tmp_path):
    import json
    from pipeline import audio
    fps, sr = 100, 8000
    midi = np.full(60 * fps, 60.0, np.float32)
    midi[30 * fps:45 * fps] = 72
    audio.save_wav(tmp_path / "original.wav", np.zeros((60 * sr, 2), np.float32), sr)
    sec = section.make_section(tmp_path, midi)
    assert round(sec["start_s"]) == 30 and sec["candidates"][0]["start_s"] == sec["start_s"]
    new = section.choose_section(tmp_path, midi, 2.0)
    saved = json.loads((tmp_path / "section.json").read_text(encoding="utf-8"))
    assert saved["start_s"] == 2.0 and saved["end_s"] == 17.0 and saved["chosen_by_user"]
    assert saved["high_note"] == "C4" and saved["candidates"] == sec["candidates"] == new["candidates"]
    y, _ = audio.load(tmp_path / "section_clip.wav")
    assert abs(len(y) / sr - 15) < 0.05
    late = section.choose_section(tmp_path, midi, 999)            # clamped to the song
    assert late["end_s"] == 60.0 and late["start_s"] == 45.0


def test_parse_video_id():
    vid = "psZ1g9fMfeo"
    for link in [f"https://www.youtube.com/watch?v={vid}", f"https://youtube.com/watch?feature=x&v={vid}&t=1",
                 f"https://youtu.be/{vid}?si=abc", f"https://m.youtube.com/watch?v={vid}",
                 f"https://music.youtube.com/watch?v={vid}", f"youtube.com/shorts/{vid}",
                 f"https://www.youtube.com/embed/{vid}", vid]:
        assert parse_video_id(link) == vid, link
    for text in ["chung ta cua hien tai", "hello world", "Hãy trao cho anh", "abcdefghijk", ""]:
        assert parse_video_id(text) is None, text


def test_fmt_duration():
    assert fmt_duration(303) == "5:03"
    assert fmt_duration(891) == "14:51"
    assert fmt_duration(3725) == "1:02:05"
    assert fmt_duration(None) == ""
