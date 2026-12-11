"""Step 0.2 — check that the GPU works for every heavy tool, using GENERATED audio.

Run:  .venv\\Scripts\\python.exe scripts\\check_gpu.py

Checks:
  1. torch sees the CUDA GPU
  2. demucs htdemucs (two stems) on a 60 s test song — time it
  3. torchcrepe 'full' on 60 s of voice-like audio — time + accuracy (GPU and CPU)
  4. pylibrb shifts a 440 Hz tone by +3 semitones -> expect ~523 Hz, same length
"""
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import torch

SR = 44100
rng = np.random.default_rng(0)


def voice(midi_notes, note_sec, sr):
    """Harmonic tone with vibrato (voice-like). Returns audio + true MIDI per sample."""
    n = int(note_sec * sr)
    true_midi = np.repeat(np.asarray(midi_notes, float), n)
    t = np.arange(len(true_midi)) / sr
    midi_t = true_midi + 0.4 * np.sin(2 * np.pi * 5.5 * t)
    f0 = 440 * 2 ** ((midi_t - 69) / 12)
    phase = 2 * np.pi * np.cumsum(f0) / sr
    y = sum((0.6 ** k) * np.sin(k * phase) for k in range(1, 8))
    return (y / np.abs(y).max() * 0.5).astype(np.float32), true_midi


def main():
    print("== 1. torch + CUDA")
    print(f"torch {torch.__version__}, CUDA build {torch.version.cuda}, available: {torch.cuda.is_available()}")
    if torch.cuda.is_available():
        p = torch.cuda.get_device_properties(0)
        print(f"GPU: {p.name}, {p.total_memory / 1024**3:.1f} GB VRAM")

    tmp = Path(tempfile.mkdtemp(prefix="kkf_gpu_"))

    # ---- 2. demucs on a fake 60 s song: voice + bass + noise "drums"
    print("\n== 2. demucs htdemucs two-stems, 60 s test song")
    notes = rng.integers(57, 74, size=120)
    v, _ = voice(notes, 0.5, SR)
    t = np.arange(len(v)) / SR
    bass = 0.25 * np.sin(2 * np.pi * 55 * t * (1 + (np.floor(t / 2) % 4) * 0.25))
    drums = 0.3 * rng.standard_normal(len(v)) * (np.mod(t, 0.5) < 0.04)
    song = np.stack([v + bass + drums, v + bass + drums], axis=1)
    song = (song / np.abs(song).max() * 0.8).astype(np.float32)
    src = tmp / "test_song.wav"
    sf.write(src, song, SR)
    for device in (["cuda"] if torch.cuda.is_available() else []) + ["cpu"]:
        out = tmp / f"demucs_{device}"
        t0 = time.time()
        r = subprocess.run([sys.executable, "-m", "demucs", "-n", "htdemucs", "--two-stems", "vocals",
                            "-d", device, "-o", str(out), str(src)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        dt = time.time() - t0
        ok = (out / "htdemucs" / "test_song" / "vocals.wav").exists()
        print(f"{device:4s}: {'OK ' if ok else 'FAILED'} {dt:5.1f} s for 60 s audio (includes model load)")
        if not ok:
            print(r.stderr[-2000:])

    # ---- 3. torchcrepe full, 60 s of 16 kHz voice
    print("\n== 3. torchcrepe 'full', 60 s voice-like audio")
    import torchcrepe
    audio16, true16 = voice(rng.integers(55, 72, size=120), 0.5, 16000)
    x = torch.from_numpy(audio16)[None]
    for device in (["cuda"] if torch.cuda.is_available() else []) + ["cpu"]:
        if device == "cuda":  # warm-up (model load + CUDA init) not counted
            torchcrepe.predict(x[:, :16000], 16000, 160, 65, 1050, "full", batch_size=512, device=device)
            torch.cuda.synchronize()
        t0 = time.time()
        f0, per = torchcrepe.predict(x, 16000, hop_length=160, fmin=65, fmax=1050, model="full",
                                     return_periodicity=True, batch_size=512, device=device)
        dt = time.time() - t0
        f0 = f0[0].cpu().numpy()
        per = per[0].cpu().numpy()
        midi = 69 + 12 * np.log2(f0 / 440)
        truth = true16[::160]
        m = min(len(midi), len(truth))
        voiced = per[:m] > 0.5
        err = np.abs(midi[:m][voiced] - truth[:m][voiced])
        print(f"{device:4s}: {dt:5.1f} s for 60 s | voiced {voiced.mean() * 100:4.1f}% | "
              f"median error {np.median(err) * 100:3.0f} cents | frames off >1 semitone: {(err > 1).mean() * 100:.1f}%")

    # ---- 4. pylibrb +3 semitones on a 440 Hz tone
    print("\n== 4. pylibrb R3 (ENGINE_FINER) +3 semitones on 440 Hz")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from pipeline.shift import shift_array
    tone = (0.5 * np.sin(2 * np.pi * 440 * np.arange(10 * SR) / SR)).astype(np.float32)
    stereo = np.stack([tone, tone], axis=1)
    t0 = time.time()
    shifted = shift_array(stereo, SR, 3)
    dt = time.time() - t0
    seg = shifted[SR:2 * SR, 0]
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    peak = np.argmax(spec) * SR / len(seg)
    print(f"in {len(stereo)} samples -> out {len(shifted)} samples | peak {peak:.1f} Hz "
          f"(expected {440 * 2 ** (3 / 12):.1f}) | {dt:.1f} s")


if __name__ == "__main__":
    main()
