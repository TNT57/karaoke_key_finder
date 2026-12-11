"""Step 10 — shift the music by N semitones with Rubber Band R3 (pylibrb, ENGINE_FINER).

pylibrb accepts at most ~524,288 samples per call, so the song is fed in chunks:
study() every chunk, then process() every chunk, collecting output as it comes.
"""
import tempfile
from pathlib import Path

import numpy as np
import pylibrb
from pylibrb import Option, RubberBandStretcher

from . import audio

CHUNK = 262_144          # samples per call (below pylibrb's 524,288 limit)
WARN_ABOVE = 4           # |shift| > 4 may sound less natural


def shift_array(y: np.ndarray, sr: int, semitones: float, time_ratio: float = 1.0) -> np.ndarray:
    """y: float32 (samples, channels). Returns the shifted audio, same channels.
    Length = len(y) * time_ratio (time_ratio 1.0 = same length; tests use it to simulate tempo)."""
    y = np.asarray(y, dtype=np.float32)
    if y.ndim == 1:
        y = y[:, None]
    n_in, ch = y.shape
    n = int(round(n_in * time_ratio))
    if abs(semitones) < 1e-6 and abs(time_ratio - 1.0) < 1e-9:
        return y.copy()

    st = RubberBandStretcher(sr, ch, Option.PROCESS_OFFLINE | Option.ENGINE_FINER,
                             initial_time_ratio=time_ratio, initial_pitch_scale=2.0 ** (semitones / 12.0))
    st.set_max_process_size(CHUNK)
    st.set_expected_input_duration(n_in)
    rb = np.ascontiguousarray(pylibrb.reorder_to_rb(y, samples_axis=0))  # (channels, samples)

    starts = list(range(0, n_in, CHUNK))
    for i, s in enumerate(starts):
        st.study(np.ascontiguousarray(rb[:, s:s + CHUNK]), final=(i == len(starts) - 1))

    out = []
    for i, s in enumerate(starts):
        st.process(np.ascontiguousarray(rb[:, s:s + CHUNK]), final=(i == len(starts) - 1))
        if st.available() > 0:
            out.append(st.retrieve_available())
    while not st.is_done():
        if st.available() > 0:
            out.append(st.retrieve_available())
        else:  # nothing left to pull
            break
    if st.available() > 0:
        out.append(st.retrieve_available())

    res = np.concatenate(out, axis=pylibrb.SAMPLES_AXIS) if out else np.zeros((ch, 0), np.float32)
    res = np.asarray(pylibrb.reorder_from_rb(res, [None, ch]))  # (samples, channels)
    # Offline mode gives len(y) * time_ratio; guard against an off-by-a-few anyway.
    if len(res) >= n:
        res = res[:n]
    else:
        res = np.concatenate([res, np.zeros((n - len(res), ch), np.float32)])
    return res


def shift_file(src_wav: Path, semitones: float, dst_mp3: Path) -> Path:
    """Shift a WAV file and save it as MP3 (cached: skips if dst exists)."""
    dst_mp3 = Path(dst_mp3)
    if dst_mp3.exists():
        return dst_mp3
    y, sr = audio.load(src_wav)
    out = shift_array(y, sr, semitones)
    peak = float(np.abs(out).max()) if out.size else 0.0
    if peak > 0.99:  # avoid clipping after the shift
        out = out * (0.99 / peak)
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "shifted.wav"
        audio.save_wav(wav, out, sr)
        audio.wav_to_mp3(wav, dst_mp3)
    return dst_mp3


def karaoke_name(semitones: float, prefix: str = "karaoke") -> str:
    """File name for a cached shift, e.g. karaoke_-3.mp3 / karaoke_+2.mp3 / karaoke_0.mp3."""
    if abs(semitones - round(semitones)) < 1e-6:
        tag = f"{int(round(semitones)):+d}" if round(semitones) != 0 else "0"
    else:
        tag = f"{semitones:+.2f}"
    return f"{prefix}_{tag}.mp3"
