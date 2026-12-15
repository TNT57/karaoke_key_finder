# Karaoke Key Finder

Find the karaoke key that fits **your** voice, then get the music shifted to that key.

YouTube Vpop karaoke videos usually only say "Tone Nam" or "Tone Nữ". But every voice is different. This app
listens to you sing the hardest part of a song, compares your notes with the original singer, and tells you
how many steps to shift (for example **−3**). Then it makes a karaoke track in your key.

> **Personal use only.** Downloading from YouTube is against YouTube's terms. Do not host this app publicly.
> Never commit songs or voice recordings: `data/` is gitignored.

---

## How it works

```
Pick a song on YouTube
  → download the audio                          (yt-dlp)
  → split voice and music                       (demucs, htdemucs two stems)
  → read the singer's notes                     (torchcrepe "full", 10 ms per note)
  → find the highest and the lowest part        (you do not need to know the song; a last chorus that
                                                 goes up in key is found too)
  → once per phone: a voice check               (your lowest and highest easy note, ~20 s)
  → you hear that part once, then sing it ALONE (nothing plays while you record)
  → read your notes and compare                 (DTW in half steps, octave-free; looks in the whole song
                                                 if you sang another verse)
  → does the WHOLE song fit your voice there?   (if not: the nearest key that does)
  → your key: e.g. −3, plus a confidence check
  → shift the music-only track to your key      (live in the browser: Signalsmith Stretch)
```

Two ways to use it:

| Mode | When | What happens |
|---|---|---|
| **Find my key** | You don't know your key | Listen → sing ~15 s alone → key + karaoke track |
| **I know my shift** (Quick mode) | You found a karaoke video, it is just a bit too high or low | Pick −/+ steps → the video's own audio is shifted |

**Sing with a karaoke video:** on the player screen, pick a karaoke video from YouTube. Its picture and lyrics play
from YouTube (muted, not downloaded), and the music plays in your key, in step. The app gets the video's sound once
(about 1 minute), measures its key itself, and changes it live. You can also keep the video and use the original
song's music; that works when the karaoke video has the same arrangement. Needs internet; YouTube may show ads.

---

## Setup (once)

Tested on Windows 11, Python 3.12, RTX 3050 4 GB (CUDA 12.6). Without a GPU it still works, just slower.

Tools: Git, ffmpeg, Deno, mkcert, uv, Node.js 22 (`scripts/setup_step01.ps1` installs them with winget).

```powershell
uv python install 3.12
uv venv --python 3.12 .venv
uv pip install --python .venv torch torchaudio --index-url https://download.pytorch.org/whl/cu126
uv pip install --python .venv -r backend/requirements.txt
cd frontend; npm install; cd ..
```

Check the GPU (optional): `.venv\Scripts\python.exe scripts\check_gpu.py`

---

## Run it

### On the laptop

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start.ps1
```

This opens the backend in a new window and the website at **http://localhost:3000**.
The first start takes ~20 s (loading PyTorch).

### On your phone (same Wi-Fi)

Browsers only allow the microphone on `https://` (or on `localhost`), so phones need HTTPS.

1. **Once:** set the laptop's Wi-Fi to **Private** (Settings → Network & internet → Wi-Fi → your network → Private).
2. **Once:** allow the port in Windows Firewall. Run PowerShell **as Administrator**:
   ```powershell
   New-NetFirewallRule -DisplayName "Karaoke Key Finder" -Direction Inbound -Protocol TCP -LocalPort 3443 -Action Allow -Profile Private
   ```
3. Start with the phone option:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -Phone
   ```
   It makes a certificate (first time only), builds the site, and prints the address, e.g. `https://192.168.20.30:3443`.
4. Open that address on the phone. The browser warns "not private" once: tap **Advanced → Proceed**.

If the laptop's Wi-Fi IP changes, run `scripts\make_cert.ps1` again.

---

## Tips for a good result

- Sing in a **quiet room**. Hold the phone or laptop 20–40 cm from your mouth.
- Listen to the part once, then sing **the same part**. 8–15 seconds is best.
- Sing in the key that feels **natural for you**. You do not need to match the singer.
- Sing the words (or "la la") with a steady, clear voice. Whispering and talking do not work.
- Wired earphones are better than Bluetooth for listening.
- **Voice check:** stop at notes that are *easy*, not at the limit. It is saved on this phone only. Another person
  singing? Tap "Not you? Check again" above the recorder.
- On the player, try **Highest part** and **Lowest part** first. If both feel fine, the whole song will.
- "Low confidence" means: please sing again. Then use **Too high / Just right / Too low** on the player to fine-tune.
- **Lyrics.** The official lyrics are under the player. Play the music, then tap the line you are singing: the lyrics follow the music to the end of the song, repeats included. One tap is normally enough (tap again if they are out of step). If they belong to another song with the same name, pick another version in "Wrong song?".
- **Check the charts.** Before you sing, the note chart shows the melody of the part and how long each note is held. If the pink line jumps to a strange high note that you do not hear in the song, it is probably a backing voice. If the chosen part has no words (only "aaa" or "hú" — an ad-lib), tap one of the other high parts under the song chart. After you sing, "Check it yourself" draws your notes (blue dots, moved by your key) on the singer's line (pink). If the dots sit on the line, the key is right.

**The karaoke room hint** ("press Key ▼ 3 times") is only true if the room's version is in the original singer's key.

---

## Command line

From the `backend` folder, with `..\.venv\Scripts\python.exe`:

```powershell
..\.venv\Scripts\python.exe cli.py search "nơi này có anh"
..\.venv\Scripts\python.exe cli.py prepare FN7ALfpGxiI
..\.venv\Scripts\python.exe cli.py run FN7ALfpGxiI --recording C:\path\to\me.webm
..\.venv\Scripts\python.exe cli.py quick https://youtu.be/FN7ALfpGxiI --shift -2
..\.venv\Scripts\python.exe cli.py karaoke-source FN7ALfpGxiI <karaoke_video_id> --shift -3
```

Any audio format works for `--recording` (ffmpeg converts it).

---

## Tests

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -m "not slow"     # fast: maths + synthetic audio + API
..\.venv\Scripts\python.exe -m pytest                   # all, incl. real songs (needs cached songs in data/)
```

Current results: the brain is 99.7% exact on 300+ simulated singers (random key, tempo 0.8–1.2×, drift,
partial singing, octave jumps). On 3 real Vpop songs, 36 of 36 shifted/stretched/cut test cases are correct.

---

## Project layout

```
backend/
  pipeline/      download, separate, pitch, section, compare (the brain), shift, karaoke_source, song
  api.py         FastAPI (one heavy job at a time)
  cli.py         command line
  tests/
frontend/        Next.js website; /api/* is forwarded to the backend on port 8000
  server.mjs     HTTPS server for phones
scripts/         setup, start, certificate
research/        experiments from the design review (not app code)
data/            song cache per YouTube video ID (gitignored)
```

Details of the algorithm and all decisions: [CLAUDE.md](CLAUDE.md).
