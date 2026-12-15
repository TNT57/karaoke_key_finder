# Are CREPE and demucs correct? (2026-12-13)

Script: `research/verify_models.py` (run from the project folder: `.venv/Scripts/python.exe research/verify_models.py`).
13 saved songs, the 30 s around the part the app uses. GPU (RTX 3050).

## 1. CREPE with a known answer (synthetic voice)

Real melody shapes from the 13 songs, sung by a voice-like synth (harmonics, 3 formants, ±30 cent vibrato, breath).
Truth = the melody we put in.

| Test | Notes found | Median error | Within 50 cents | Octave mistakes |
|---|---|---|---|---|
| Clean voice | 99.9% | 16 c | 99.5% | 0.0% |
| + music 10 dB quieter | 99.4% | 16 c | 99.3% | 0.0% |
| + music only 3 dB quieter | 95.4% | 16 c | 98.3% | 0.4% |

The 16 c median is mostly the vibrato (CREPE follows the centre of it, as wanted).
"Extra" frames (CREPE says singing in short gaps) are mainly the 5-frame median filter filling tiny gaps — on purpose.

## 2. CREPE vs pYIN on the real separated vocals

Two different pitch trackers. Where both hear singing they agree on **94–100%** of frames (12 of 13 songs ≥ 96%).
Almost all disagreements are exactly one octave (0–5.5%: Đại minh tinh 5.5%, Hoa nở không màu 3.7%).
The key brain folds octaves (`circ`), so octave slips cannot change the key. They can change the "highest note" text and
which part is chosen → the part picker covers that.

## 3. Demucs with a known singer (remix test)

Singer of song A (from its `vocals.wav`) + music of song B (its `music.wav`) → demucs → CREPE.
Truth = CREPE on singer A before mixing. Then the key brain: user = truth moved by k (first 3 s cut).

| Mix | Vocal SDR | Notes found | Within 50 c | Key −3 / +2 / +5 |
|---|---|---|---|---|
| Đại minh tinh + Để Mị | 7 dB | 67% | 93% | ✓ ✓ ✓ |
| Bùa yêu + Nơi này có anh | 13 dB | 94% | 96% | ✓ ✓ ✓ |
| Nơi này có anh + Lạc trôi | 8 dB | 92% | 95% | ✓ ✓ ✓ |
| Để Mị + Xin lỗi | 13 dB | 92% | 98% | ✓ ✓ ✓ |
| Nơi này có anh (audio) + Xin lỗi | 14 dB | 94% | 98% | ✓ ✓ ✓ |
| Lạc trôi + Tháng tư | 12 dB | 88% | 70% (29% octave) | ✓ ✓ ✓ |

**Key: 18 of 18 right, all confident.** Weak spots: the airy ad-lib in Đại minh tinh (67% of notes kept) and octave
slips on Lạc trôi's high part. Caveat: B's `music.wav` is itself a demucs output with a little voice left in it, so
"extra" notes and some octave slips here come from B's leftover voice, not only from demucs.

## 4. Listening check (for human ears)

`data/songs/<id>/check_pitch.wav` (gitignored): left ear = the song's chosen part, right ear = a beep that follows
what CREPE heard. Use headphones. If the beep follows the singer's melody, CREPE is right. If the beep is far above
or below the singer, it is an octave slip or a backing voice.

## Conclusion

CREPE and demucs are not the weak link for the key. The remaining risks are (a) ad-libs / backing voices in the
chosen part (part picker), and (b) real users singing alone (Nathan's real test).
