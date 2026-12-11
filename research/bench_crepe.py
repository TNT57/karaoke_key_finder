"""Benchmark torchcrepe speed + accuracy on a synthetic 'singing' signal with known notes."""
import time
import numpy as np
import torch
import torchcrepe

SR = 16000
torch.set_num_threads(4)


def synth_melody(midi_notes, note_sec=0.5, sr=SR, vibrato_cents=40, vib_hz=5.5):
    """Harmonic tone (like a voice) with vibrato. Returns audio + true midi per sample."""
    n = int(note_sec * sr)
    t_all = np.arange(n * len(midi_notes)) / sr
    true_midi = np.repeat(np.array(midi_notes, float), n)
    midi_t = true_midi + (vibrato_cents / 100) * np.sin(2 * np.pi * vib_hz * t_all)
    f0 = 440 * 2 ** ((midi_t - 69) / 12)
    phase = 2 * np.pi * np.cumsum(f0) / sr
    y = sum((0.6 ** k) * np.sin(k * phase) for k in range(1, 8))  # 7 harmonics
    y = y / np.abs(y).max() * 0.5
    return y.astype(np.float32), true_midi


rng = np.random.default_rng(0)
notes = rng.integers(55, 72, size=120)  # 120 notes x 0.5 s = 60 s, G3..B4
audio, true_midi = synth_melody(notes)

for model in ["tiny", "full"]:
    x = torch.from_numpy(audio)[None]
    t0 = time.time()
    f0, per = torchcrepe.predict(x, SR, hop_length=160, fmin=65, fmax=1050,
                                 model=model, return_periodicity=True,
                                 batch_size=512, device="cpu")
    dt = time.time() - t0
    f0 = f0[0].numpy(); per = per[0].numpy()
    midi = 69 + 12 * np.log2(f0 / 440)
    truth = true_midi[::160]
    m = min(len(midi), len(truth)); midi, truth, per = midi[:m], truth[:m], per[:m]
    voiced = per > 0.5
    err = np.abs(midi[voiced] - truth[voiced])
    print(f"{model:5s}: {dt:5.1f} s for 60 s audio  -> {dt/60*240:5.0f} s for a 4-min song | "
          f"voiced {voiced.mean()*100:4.1f}% | median err {np.median(err)*100:4.0f} cents | "
          f"frames off by >1 semitone: {(err>1).mean()*100:.1f}%")
