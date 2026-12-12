"""Are CREPE (pitch) and demucs (voice/music split) correct? Tests where the right answer is KNOWN.

1. CREPE on synthetic voices: real melody shapes (taken from the saved songs), sung by a
   voice-like synth (harmonics + formants + vibrato + breath), clean and with backing music.
   Truth = the melody we put in. Measures: notes found, cents error, octave mistakes.
2. CREPE vs pYIN on the real separated vocals: two different pitch trackers. Where they agree,
   both are very likely right; octave disagreements show where one of them jumps.
3. Demucs remix: singer of song A + music of song B -> demucs -> CREPE. Truth = CREPE on the
   clean singer A (before mixing). Measures: notes kept, pitch agreement, vocal bleed left in music.
4. Listening files (data/songs/<id>/check_pitch.wav, gitignored): left ear = the song, right ear =
   a beep that follows what CREPE heard. If the beep follows the singer, CREPE is right.

Run:  .venv/Scripts/python.exe research/verify_models.py [1 2 3 4]   (from the project folder; uses the GPU)
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from pipeline import pitch  # noqa: E402
from pipeline.compare import compare  # noqa: E402
from pipeline.separate import MODEL  # noqa: E402

SR, FPS = pitch.SR, pitch.FPS
SONGS = ROOT / "data" / "songs"
rng = np.random.default_rng(7)


def songs():
    need = ("vocals.wav", "music.wav", "original.wav", "section.json", "singer_pitch.npz")
    return [d for d in sorted(SONGS.iterdir()) if all((d / f).exists() for f in need)]


def title(d):
    return json.loads((d / "meta.json").read_text(encoding="utf-8")).get("title", "")[:40]


def seg(d, pad_s=7.5):
    """30 s around the chosen part (the part the app actually uses)."""
    sec = json.loads((d / "section.json").read_text(encoding="utf-8"))
    return max(0.0, sec["start_s"] - pad_s), sec["end_s"] + pad_s


def cut(path, a, b, sr_out=SR):
    return librosa.load(str(path), sr=sr_out, mono=True, offset=a, duration=b - a)[0]


def stats(truth, est):
    """Frames where truth has a note: recall, and errors on frames where both have a note."""
    n = min(len(truth), len(est))
    t, e = truth[:n], est[:n]
    tv, ev = np.isfinite(t), np.isfinite(e)
    both = tv & ev
    d = e[both] - t[both]
    cents = np.abs(d) * 100
    octave = np.abs(np.abs(d) - 12) < 1.0
    return {
        "recall": both.sum() / max(1, tv.sum()),            # sung frames that CREPE also found
        "false_on": (ev & ~tv).sum() / max(1, (~tv).sum()),  # silent frames CREPE called singing
        "median_cents": float(np.median(cents)) if both.any() else np.nan,
        "within_50c": float((cents <= 50).mean()) if both.any() else np.nan,
        "octave_err": float(octave.mean()) if both.any() else np.nan,
    }


def fmt(s):
    return (f"found {s['recall']:6.1%}  extra {s['false_on']:5.1%}  median err {s['median_cents']:5.1f} c  "
            f"within 50c {s['within_50c']:6.1%}  octave {s['octave_err']:5.1%}")


# ------------------------------------------------------------------ 1. synthetic voice
def synth_voice(midi_line, music=None, music_db=None):
    """Voice-like signal from a MIDI line at 100 fps (NaN = silence). Truth = midi_line."""
    n = len(midi_line) * (SR // FPS)
    fr = np.arange(len(midi_line))
    on = np.isfinite(midi_line)
    m_f = np.interp(fr, fr[on], midi_line[on])
    tt = np.arange(n) / SR
    m_s = np.interp(tt * FPS, fr, m_f)
    vib = 0.3 * np.sin(2 * np.pi * 5.5 * tt)                             # +-30 cents vibrato
    f0 = 440 * 2 ** ((m_s + vib - 69) / 12)
    phase = 2 * np.pi * np.cumsum(f0) / SR
    y = np.zeros(n)
    for k in range(1, 30):                                               # harmonics shaped by 3 formants
        fk = k * f0
        amp = (np.exp(-((fk - 700) / 300) ** 2) + 0.6 * np.exp(-((fk - 1200) / 400) ** 2)
               + 0.3 * np.exp(-((fk - 2600) / 500) ** 2) + 0.05) / k ** 0.5
        y += np.where(fk < SR / 2 - 500, amp * np.sin(k * phase), 0)
    gate = np.convolve(np.interp(tt * FPS, fr, on.astype(float)), np.ones(160) / 160, "same")
    y = y * gate + 0.003 * rng.standard_normal(n) * gate                 # + breath
    y /= np.max(np.abs(y)) + 1e-9
    if music is not None:
        mus = np.pad(music, (0, max(0, n - len(music))))[:n]
        y = y + mus / (np.std(mus) + 1e-9) * np.std(y) * 10 ** (-music_db / 20)
    return (0.5 * y / (np.max(np.abs(y)) + 1e-9)).astype(np.float32)


def exp1(ds):
    print("\n=== 1. CREPE on synthetic voices (truth = the melody we put in; vibrato is +-30 c) ===")
    res = {"clean voice": [], "music 10 dB lower": [], "music 3 dB lower": []}
    for d in ds:
        a, b = seg(d)
        line = pitch.singer_pitch(d)[int(a * FPS):int(b * FPS)].astype(float)  # a real melody shape
        music = cut(d / "music.wav", a, b)
        for name, mus, db in (("clean voice", None, None), ("music 10 dB lower", music, 10),
                              ("music 3 dB lower", music, 3)):
            res[name].append(stats(line, pitch.pitch_from_array(synth_voice(line, mus, db))))
    for name, rs in res.items():
        avg = {k: float(np.nanmean([r[k] for r in rs])) for k in rs[0]}
        print(f"  {name:18s} {fmt(avg)}")


# ------------------------------------------------------------------ 2. CREPE vs pYIN
def exp2(ds):
    print("\n=== 2. CREPE vs pYIN on the real separated vocals (the 30 s the app uses) ===")
    for d in ds:
        a, b = seg(d)
        y = cut(d / "vocals.wav", a, b)
        cre = pitch.singer_pitch(d)[int(a * FPS):int(b * FPS)]
        f0, vflag, vprob = librosa.pyin(y, fmin=65, fmax=1050, sr=SR, frame_length=1024, hop_length=160)
        py = np.where(vflag & (vprob > 0.5), 69 + 12 * np.log2(np.where(f0 > 0, f0, 1) / 440), np.nan)
        n = min(len(cre), len(py))
        c, p = cre[:n], py[:n]
        both = np.isfinite(c) & np.isfinite(p)
        dd = np.abs(c[both] - p[both])
        agree, octv = (dd <= 0.5).mean(), (np.abs(dd - 12) <= 0.5).mean()
        print(f"  {d.name} {title(d):40s} both sing {both.mean():5.1%} | agree {agree:6.1%}  octave apart "
              f"{octv:5.1%}  other {1 - agree - octv:5.1%} | p90 CREPE {np.nanpercentile(c, 90):5.1f} "
              f"pYIN {np.nanpercentile(p, 90):5.1f}")


# ------------------------------------------------------------------ 3. demucs remix
def demucs(path, out):
    cmd = [sys.executable, "-m", "demucs", "-n", MODEL, "--two-stems", "vocals", "-d", "cuda", "-o", str(out), str(path)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise RuntimeError(r.stderr[-1500:])
    stem = Path(out) / MODEL / Path(path).stem
    return stem / "vocals.wav", stem / "no_vocals.wav"


def sdr(ref, est):
    n = min(len(ref), len(est))
    r, e = ref[:n], est[:n]
    return 10 * np.log10(np.sum(r ** 2) / (np.sum((r - e) ** 2) + 1e-12) + 1e-12)


def exp3(ds):
    print("\n=== 3. Demucs remix: singer A + music B -> demucs -> CREPE (truth = CREPE on clean singer A) ===")
    for i in range(min(6, len(ds))):
        A, B = ds[i], ds[(i + 3) % len(ds)]
        a, b = seg(A)
        voc = librosa.load(str(A / "vocals.wav"), sr=44100, mono=True, offset=a, duration=b - a)[0]
        mus = librosa.load(str(B / "music.wav"), sr=44100, mono=True, offset=seg(B)[0], duration=b - a)[0]
        n = min(len(voc), len(mus))
        scale = 0.9 / (np.max(np.abs(voc[:n] + mus[:n])) + 1e-9)
        voc, mus = voc[:n] * scale, mus[:n] * scale
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "mix.wav"
            sf.write(src, np.stack([voc + mus] * 2, 1), 44100)
            v_wav, m_wav = demucs(src, tmp)
            v_est = librosa.load(str(v_wav), sr=44100, mono=True)[0]
            m_est16 = librosa.load(str(m_wav), sr=SR, mono=True)[0]
        truth = pitch.pitch_from_array(librosa.resample(voc, orig_sr=44100, target_sr=SR))
        est = pitch.pitch_from_array(librosa.resample(v_est, orig_sr=44100, target_sr=SR))
        left = pitch.pitch_from_array(m_est16)
        n2 = min(len(truth), len(left))
        tv = np.isfinite(truth[:n2])
        bleed = (tv & np.isfinite(left[:n2]) & (np.abs(left[:n2] - truth[:n2]) <= 0.5)).sum() / max(1, tv.sum())
        # what matters: does the KEY come out right when the singer's notes come through demucs?
        # user = the clean singer's notes moved by k, first 3 s cut (like singing alone)
        keys = []
        for k in (-3, 2, 5):
            r = compare(est, (truth + k)[300:])
            keys.append(f"{k:+d}->{r['shift']:+d}{'' if r['confident'] else '?'}")
        print(f"  {A.name}+{B.name[:4]}  vocal SDR {sdr(voc, v_est):5.1f} dB | {fmt(stats(truth, est))} | "
              f"singer left in music {bleed:5.1%} | key {' '.join(keys)}")


# ------------------------------------------------------------------ 4. listening files
def exp4(ds):
    print("\n=== 4. Listening files (left ear = song, right ear = beep that follows CREPE) ===")
    for d in ds:
        sec = json.loads((d / "section.json").read_text(encoding="utf-8"))
        a, b = sec["start_s"], sec["end_s"]
        y, sr = librosa.load(str(d / "original.wav"), sr=22050, mono=True, offset=a, duration=b - a)
        midi = pitch.singer_pitch(d)[int(a * FPS):int(b * FPS)].astype(float)
        tt, fr = np.arange(len(y)) / sr, np.arange(len(midi)) / FPS
        on = np.interp(tt, fr, np.isfinite(midi).astype(float)) > 0.5
        f = 440 * 2 ** ((np.interp(tt, fr, np.where(np.isfinite(midi), midi, 69)) - 69) / 12)
        beep = np.convolve(0.25 * np.sin(2 * np.pi * np.cumsum(f) / sr) * on, np.ones(64) / 64, "same")
        out = d / "check_pitch.wav"
        sf.write(out, np.stack([y / (np.max(np.abs(y)) + 1e-9) * 0.8, beep], 1), sr)
        print(f"  {out.relative_to(ROOT)}   ({title(d)})")


if __name__ == "__main__":
    ds = songs()
    which = sys.argv[1:] or ["1", "2", "3", "4"]
    print(f"{len(ds)} prepared songs")
    for k, fn in (("1", exp1), ("2", exp2), ("3", exp3), ("4", exp4)):
        if k in which:
            fn(ds)
