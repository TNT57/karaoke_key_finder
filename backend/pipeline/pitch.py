"""Steps 4 + 7 — read the notes (pitch over time) of a voice with torchcrepe.

Output: MIDI note numbers, one value every 10 ms (100 frames per second).
NaN = nobody is clearly singing in that frame.
Frame i covers time i * 0.01 s. For N samples at 16 kHz there are N // 160 + 1 frames.
"""
import os
from pathlib import Path

import numpy as np
import scipy.signal

from . import audio

SR = 16000
HOP = 160
FPS = SR // HOP            # 100 frames per second
FMIN, FMAX = 65.0, 1050.0
PERIODICITY_MIN = 0.5      # "someone is clearly singing here"
MEDIAN_FRAMES = 5
OCTAVE_RULE = 1            # bump when fix_octaves changes: saved pitch files are checked again
QUIET_DB = -30.0           # singer only: notes this far below the song's loud singing are demucs leftovers


def default_device() -> str:
    import torch
    return "cuda" if torch.cuda.is_available() else "cpu"


def default_model() -> str:
    # Same model for singer and user. 'full' everywhere (correctness first);
    # set KKF_CREPE_MODEL=tiny only as a CPU speed fallback.
    return os.environ.get("KKF_CREPE_MODEL", "full")


def n_frames(n_samples: int) -> int:
    return n_samples // HOP + 1


def active_segments(y: np.ndarray, rel_db: float = -35.0, pad_s: float = 0.3,
                    merge_gap_s: float = 1.0) -> list[tuple[int, int]]:
    """Find the parts of the audio that have sound (skip long silences to save time).
    Returns (start_frame, end_frame) pairs, end exclusive."""
    import librosa
    nf = n_frames(len(y))
    if len(y) < 1024:
        return [(0, nf)] if len(y) else []
    rms = librosa.feature.rms(y=y, frame_length=1024, hop_length=HOP, center=True)[0][:nf]
    ref = np.percentile(rms, 99)
    if ref <= 1e-5:
        return []
    active = rms > max(ref * 10 ** (rel_db / 20), 1e-4)
    if not active.any():
        return []
    pad = int(pad_s * FPS)
    idx = np.flatnonzero(active)
    segs = []
    s, e = idx[0], idx[0] + 1
    for i in idx[1:]:
        if i - e <= merge_gap_s * FPS:
            e = i + 1
        else:
            segs.append((s, e))
            s, e = i, i + 1
    segs.append((s, e))
    return [(max(0, a - pad), min(nf, b + pad)) for a, b in segs]


def _crepe(x: np.ndarray, device: str, model: str, batch_size: int):
    import torch
    import torchcrepe
    t = torch.from_numpy(np.ascontiguousarray(x, dtype=np.float32))[None]
    f0, per = torchcrepe.predict(t, SR, hop_length=HOP, fmin=FMIN, fmax=FMAX, model=model,
                                 return_periodicity=True, batch_size=batch_size, device=device)
    return f0[0].cpu().numpy().astype(np.float64), per[0].cpu().numpy().astype(np.float64)


def _crepe_safe(x, device, model):
    """Run crepe; on GPU out-of-memory try a smaller batch, then the CPU."""
    import torch
    if device == "cuda":
        for bs in (512, 128, 32):
            try:
                return _crepe(x, device, model, bs)
            except torch.cuda.OutOfMemoryError:
                torch.cuda.empty_cache()
        device = "cpu"
    return _crepe(x, device, model, 256)


def pitch_from_array(y: np.ndarray, device: str | None = None, model: str | None = None,
                     skip_silence: bool = True) -> np.ndarray:
    """y: mono float32 at 16 kHz. Returns MIDI per 10 ms frame (NaN = not singing)."""
    device = device or default_device()
    model = model or default_model()
    nf = n_frames(len(y))
    f0 = np.full(nf, np.nan)
    per = np.zeros(nf)
    segs = active_segments(y) if skip_silence else [(0, nf)]
    for a, b in segs:
        s0, s1 = a * HOP, min(len(y), b * HOP)
        if s1 - s0 < 1024:  # too short to read
            continue
        f, p = _crepe_safe(y[s0:s1], device, model)
        m = min(len(f), nf - a)
        f0[a:a + m] = f[:m]
        per[a:a + m] = p[:m]
    return clean_pitch(f0, per)


def clean_pitch(f0: np.ndarray, periodicity: np.ndarray) -> np.ndarray:
    """Median-smooth BEFORE removing frames (so the filter does not mix across gaps),
    then keep frames with periodicity > 0.5, then Hz -> MIDI."""
    f0 = np.asarray(f0, float).copy()
    have = np.isfinite(f0) & (f0 > 0)
    f0[~have] = FMIN  # placeholder so the filter has numbers everywhere
    logf = scipy.signal.medfilt(np.log2(f0), MEDIAN_FRAMES)
    per = scipy.signal.medfilt(np.asarray(periodicity, float), 3)
    keep = have & (per > PERIODICITY_MIN)
    midi = 69 + 12 * (logf - np.log2(440.0))
    midi[~keep] = np.nan
    return midi.astype(np.float32)


def pitch_from_file(path: Path, **kw) -> np.ndarray:
    return pitch_from_array(audio.load_mono_16k(path), **kw)


def drop_quiet(midi: np.ndarray, y: np.ndarray, rel_db: float = QUIET_DB) -> np.ndarray:
    """Remove "ghost notes": demucs leaves near-silent bits of other instruments in vocals.wav, and crepe
    reads them as clear notes. Loud level = 95th percentile of the loudness of the sung frames."""
    import librosa
    midi = midi.copy()
    if len(y) == 0 or not np.isfinite(midi).any():
        return midi
    rms = librosa.feature.rms(y=y, frame_length=1024, hop_length=HOP, center=True)[0]
    rms = np.pad(rms, (0, max(0, len(midi) - len(rms))))[:len(midi)]
    db = 20 * np.log10(np.maximum(rms, 1e-6))
    midi[db < np.percentile(db[np.isfinite(midi)], 95) + rel_db] = np.nan
    return midi


def held_notes(midi: np.ndarray, min_s: float = 0.2, tol: float = 0.7) -> list[tuple[int, int, float]]:
    """Notes that are really held: [(start frame, end frame, midi), ...]."""
    out, i, n = [], 0, len(midi)
    while i < n:
        if not np.isfinite(midi[i]):
            i += 1
            continue
        j, ref = i + 1, float(midi[i])
        while j < n and np.isfinite(midi[j]) and abs(midi[j] - ref) <= tol:
            j += 1
            ref = float(np.median(midi[max(i, j - 30):j]))
        if j - i >= min_s * FPS:
            out.append((i, j, float(np.median(midi[i:j]))))
        i = j
    return out


def note_level(notes: list[tuple[int, int, float]], share: float) -> float:
    """The note below which `share` of the held time lies (0.98 = "the highest notes", glitches ignored)."""
    m = np.array([x[2] for x in notes])
    length = np.array([x[1] - x[0] for x in notes], float)
    o = np.argsort(m)
    return float(m[o][min(len(o) - 1, np.searchsorted(np.cumsum(length[o]) / length.sum(), share))])


def _half_energy(seg: np.ndarray, m: float) -> float:
    """How strong the sound is at 0.5, 1.5 and 2.5 x the note, against 1, 2 and 3 x. A real note has almost
    nothing there (median 0.03 on 17 songs); a note read one octave too high has (0.14-0.5)."""
    size = 4096
    if len(seg) < size:
        seg = np.pad(seg, (0, size - len(seg)))
    hop = size // 4
    frames = [seg[i:i + size] for i in range(0, len(seg) - size + 1, hop)]
    mag = np.abs(np.fft.rfft(np.array(frames) * np.hanning(size), axis=1)).mean(axis=0)
    f0 = 440.0 * 2 ** ((m - 69) / 12)

    def at(x):
        i = int(round(x * f0 * size / SR))
        return mag[max(0, i - 1):i + 2].max()
    return float(np.mean([at(k) for k in (0.5, 1.5, 2.5)]) / (np.mean([at(k) for k in (1, 2, 3)]) + 1e-9))


def fix_octaves(midi: np.ndarray, y: np.ndarray, rounds: int = 3) -> np.ndarray:
    """crepe sometimes reads a note one octave too high or too low. The key does not care, but "the highest
    part" does. So the highest and lowest held notes are checked, and moved one octave when
      - a second pitch reader (pYIN) hears the same note in the other octave, or
      - the note jumps >= 8 steps above the notes around it AND has clear energy one octave lower
        (both readers are fooled there, e.g. "Giấc mơ có thật" 3:28).
    Repeats, because that can bring up new extremes."""
    import librosa
    midi = midi.copy()
    seen: set[int] = set()
    for _ in range(rounds):
        notes = held_notes(midi)
        if not notes:
            break
        low, high = note_level(notes, 0.07), note_level(notes, 0.93)
        todo = [x for x in notes if (x[2] <= low or x[2] >= high) and x[0] not in seen]
        moved = False
        for a, b, m in todo:
            seen.add(a)
            seg = y[max(0, a - 10) * HOP:(b + 10) * HOP]
            if len(seg) < 2048:
                continue
            f, _, _ = librosa.pyin(seg, fmin=FMIN, fmax=FMAX, sr=SR, hop_length=HOP, frame_length=2048)
            diff = float(np.nanmedian(librosa.hz_to_midi(f))) - m if np.isfinite(f).any() else 0.0
            around = float(np.nanmedian(midi[max(0, a - 3 * FPS):b + 3 * FPS]))
            if abs(abs(diff) - 12) < 1:
                move = 12 * np.sign(diff)
            elif m - around >= 8 and abs(m - 12 - around) < 4 and _half_energy(y[a * HOP:b * HOP], m) >= 0.12:
                move = -12
            else:
                continue
            midi[a:b] += move
            moved = True
        if not moved:
            break
    return midi


def singer_pitch(song_folder: Path, force: bool = False) -> np.ndarray:
    """Read (or load cached) singer pitch from vocals.wav -> singer_pitch.npz."""
    song_folder = Path(song_folder)
    cache = song_folder / "singer_pitch.npz"
    model = default_model()
    midi, gated = None, False
    if cache.exists() and not force:
        with np.load(cache) as d:
            if str(d["model"]) == model:
                midi = d["midi"]
                gated = "gate_db" in d and float(d["gate_db"]) == QUIET_DB
                if gated and "octaves" in d and int(d["octaves"]) == OCTAVE_RULE:
                    return midi
    y = audio.load_mono_16k(song_folder / "vocals.wav")
    if midi is None:                       # else: saved by an older version -> only the missing clean-up steps
        midi = pitch_from_array(y, model=model)
    if not gated:
        midi = drop_quiet(midi, y)
    midi = fix_octaves(midi, y)
    tmp = song_folder / f"singer_pitch.{os.getpid()}.part.npz"
    np.savez_compressed(tmp, midi=midi, fps=FPS, model=model, gate_db=QUIET_DB, octaves=OCTAVE_RULE)
    os.replace(tmp, cache)
    return midi


def plot_pitch(midi: np.ndarray, out_png: Path, title: str = "", section: tuple | None = None) -> Path:
    """Quick picture of the pitch curve (to check backing vocals etc.)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    t = np.arange(len(midi)) / FPS
    fig, ax = plt.subplots(figsize=(16, 4.5))
    ax.plot(t, midi, ".", ms=1.2, color="#1f5fa8")
    if section:
        ax.axvspan(section[0], section[1], color="orange", alpha=0.25, label="hardest 15 s")
        ax.legend(loc="upper right")
    names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    lo, hi = 40, 84
    ok = midi[np.isfinite(midi)]
    if ok.size:
        lo, hi = int(np.floor(np.percentile(ok, 0.5))) - 2, int(np.ceil(np.percentile(ok, 99.5))) + 2
    ticks = [m for m in range(lo, hi + 1) if m % 12 in (0, 4, 7)]
    ax.set_yticks(ticks, [f"{names[m % 12]}{m // 12 - 1}" for m in ticks])
    ax.set_ylim(lo, hi)
    ax.set_xlabel("time (s)")
    ax.set_ylabel("note")
    ax.grid(alpha=0.3)
    ax.set_title(title)
    fig.tight_layout()
    fig.savefig(out_png, dpi=110)
    plt.close(fig)
    return Path(out_png)
