# Karaoke Key Finder — Project Brief for Claude Code

## 0. Current status — READ THIS FIRST

**Update 2026-12-12:** PR #1 merged, default branch = `main`, work is on branch `phase0-setup`.
Phases 0–3 are built: pipeline + CLI + tests (all pass; 204/204 real-song cases on 17 songs with the reworked key finder, 2026-12-15), FastAPI backend, Next.js website
("karaoke room screen" design), HTTPS for phones (`scripts/start.ps1 -Phone`). Tested end to end in a browser with a
fake microphone (singer shifted −3 → answer −3, confident) and Quick mode (−2 track in ~50 s).
**Not done:** Nathan's real singing test (decision gate, 5 songs + 20-s voice check),
confidence thresholds calibrated on real recordings (Method B rule kept as the spec says; see README "Tips").
(Done 2026-12-13: home Wi-Fi "EXETEL 9EE1E8 2.4G" set to Private; firewall rule "Karaoke Key Finder" allows TCP 3443 on Private networks only. Nathan confirmed the mic works on his iPhone via https://192.168.20.30:3443. The laptop's address changes: it was .42 on 2026-12-15 → run `scripts/make_cert.ps1` again.)
How to run: README.md.

### Handover notes from 2026-12-11 (older)

Steps 0.0 and 0.1 were done in a **cloud** Claude Code session, which could not run anything on the laptop (Nathan had to copy-paste every command — frustrating). From now on, work happens in a **local Claude Code session on Nathan's laptop**. **You can run commands yourself — do not ask Nathan to copy-paste commands.** Just run them (he approves in the permission prompt).

**Where things are:**
- Project folder: `D:\Personal_Stuff\AI_Project\KaraokeKeyFinder` (git clone of https://github.com/TNT57/karaoke_key_finder, public repo).
- Current branch: `tnt57/determined-sagan-veatid`. Draft PR #1 (this brief) → `main`: https://github.com/TNT57/karaoke_key_finder/pull/1. `main` holds Nathan's original brief only.
- GitHub's default branch is still `tnt57/determined-sagan-veatid` (the cloud session was not allowed to change it). Ask Nathan to set it to `main` (repo Settings → General → Default branch), or do it with `gh` if installed and logged in.
- Pushing from the laptop: Git for Windows asks Nathan to log in to GitHub in the browser the first time. `gh` CLI is not installed yet (optional: `winget install GitHub.cli`, then `gh auth login`).
- `research/`: scripts from the review (not part of the app): `acappella_check.py` = the 300-singer simulation that chose the DTW brain (6.3) — reuse its `method_dtw` as the starting point for `compare.py` and the Level-1 tests; `brain_check.py` = why Method A fails; `bench_crepe.py` = crepe speed test.

**First thing in the new session:**
1. `git pull` (the cloud session may have pushed after Nathan cloned).
2. Suggest: merge PR #1 on GitHub (it is just this brief), then switch to `main` and make one branch per phase (e.g. `phase0-setup`), each with a PR. Ask Nathan before merging.
3. Then continue with **Step 0.2** (below). Nothing of Step 0.2 is done yet.

**Done:** Step 0.0 (brief reviewed + updated), Step 0.1 (tools installed — results in section 4). Nathan also set user environment variables so big downloads go to D: — `UV_CACHE_DIR`, `UV_PYTHON_INSTALL_DIR`, `HF_HOME`, `TORCH_HOME` → `D:\Personal_Stuff\AI_Project\_cache\...`. Check they are visible in your shell (`$env:UV_CACHE_DIR`); if not, the terminal was opened before they were set → restart it.

**Next — Step 0.2 plan (already agreed with Nathan):**
1. `uv python install 3.12`, then `uv venv --python 3.12 .venv` in the project folder.
2. PyTorch with CUDA 12.6 (driver 566.07 supports CUDA ≤ 12.7; torch 2.14.1 has `cu126` Windows wheels): `uv pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu126` (~3 GB).
3. Packages: `uv pip install demucs torchcrepe librosa soundfile pylibrb "yt-dlp[default]" numpy scipy matplotlib fastapi uvicorn pytest`. Then save them to a `requirements.txt` / `pyproject.toml` so the setup is repeatable.
4. GPU test with **generated** audio (no YouTube yet): `torch.cuda.is_available()` + GPU name; demucs `htdemucs` two-stem on a 60 s test file (time it; 4 GB VRAM — if out of memory, use a smaller `--segment`); torchcrepe `full` on 60 s (time it, compare with the CPU numbers in section 5); pylibrb shift +3 on a 440 Hz tone → expect ~523 Hz.
5. Report the results to Nathan in simple English, record them in this file, and wait for his "ok" before Step 0.3.

---

## 1. Who I am and how to work with me

- I am Nathan, a recent Computer Science (AI major) graduate. English is my second language (Vietnamese is my first).
- Explain things in **simple English**. Keep technical words, but use short sentences.
- Work in **small, deliberate steps**. Label every step clearly (e.g. `Step 1.3 — Read the singer's notes`).
- After each step: tell me what you did, how to run/test it, and **wait for my "ok"** before the next step.
- Prefer automated / tool-based solutions over manual work.
- Do **not** add features that are outside the MVP scope below. If you think something is needed, ask first.
- Be honest. If something will not work well, tell me directly.

---

## 2. The problem

My friends and I (all Vietnamese) love karaoke. YouTube Vpop karaoke videos usually only say **"Tone Nam"** (male key) or **"Tone Nữ"** (female key). But every voice is different, so "Tone Nam" can still be too high or too low for me. We are not musicians, so we cannot tell "I need this song 2 steps lower".

There are also **not many Vpop karaoke tracks** on YouTube, so the app must be able to **make its own karaoke track**.

## 3. The MVP (first version)

**Top priority: CORRECTNESS of the key result.**

User flow:

```
1. User types a song name → app shows YouTube results as THUMBNAILS
   → user taps the right video (or pastes a YouTube link)
        ↓
2. App downloads the audio
        ↓
3. App splits the song into: singer voice + music only
        ↓
4. App reads the singer's notes (pitch over time)
        ↓
5. App finds the hardest part (highest notes, usually the chorus)
        ↓
6. App plays that part once (so the user knows which part)
   → user sings it ALONE — NO music playing — in the key that feels natural
   → app records (quiet room)
        ↓
7. App reads the user's notes
        ↓
8. App compares singer vs user → key shift in semitones (e.g. −3) + confidence
        ↓
9. App asks "Too high / Just right / Too low?" → adjust 1 step, try again
        ↓
10. App shifts the music-only track by that number
        ↓
11. App plays the karaoke track in the user's key 🎤
```

**Quick mode (shorter path, very common — Nathan's idea):** the user already found a karaoke video on YouTube, but it is a bit too high (or low) for them, and they want **that exact video** shifted.

```
Q1. User searches / pastes the karaoke video (same picker as step 1)
        ↓
Q2. User picks the shift with −/+ buttons (e.g. −2)
        ↓
Q3. App downloads the audio and shifts it (no splitting, no singing, no brain)
        ↓
Q4. Audio player plays it; −/+ to try another key
```

After choosing a video, the user picks: **"I know my shift" (Quick mode)** or **"Find my key" (full flow below)**.

Output shown to the user:
- An **audio player** with the music already in their key (main output).
- A small note: "Key −3 → in a karaoke room, press Key ▼ 3 times" + "(only true if the room's version is in the original singer's key)".

### Out of scope for MVP (future features — do NOT build now)
- Noise removal for noisy recordings (MVP assumes a quiet room)
- Recognising the song from singing only (Shazam-style)
- Phone app (MVP is a website that works on phone browsers)
- User accounts, login, database, payments
- ~~Lyrics display~~ — added 2026-12-13 at Nathan's request (see decisions log). Automatic timing would need Whisper (ask first)
- ~~Voice-range test screen~~ — added 2026-12-15 at Nathan's request (6.3e)

### Planned right after the core works (Step 1.8)
- Use an existing karaoke track from YouTube (less vocal bleed) and shift it to the user's key — see 6.6.

---

## 4. Tech stack

**Machine:** Nathan's Windows laptop — ASUS TUF Dash F15. Use the GPU (CUDA). CPU-only must still work (slower).
- Checked in Step 0.1: Windows 11 Home (build 26300), Intel i5-12450H (8 cores / 12 threads), 15.6 GB RAM, **RTX 3050 Laptop GPU with 4 GB VRAM**, driver 566.07 (supports CUDA up to 12.7) → use the PyTorch **cu126** build (torch 2.14.1 has Windows wheels for Python 3.12). No driver update needed.
- Project folder: **`D:\Personal_Stuff\AI_Project\KaraokeKeyFinder`**. Drive C has only ~38 GB free → keep big caches on D (`UV_CACHE_DIR`, `UV_PYTHON_INSTALL_DIR`, `HF_HOME`, `TORCH_HOME` point to `D:\Personal_Stuff\AI_Project\_cache\...`).
- Installed: Git 2.51, ffmpeg 9.1, Deno 2.9.9, mkcert 1.4.4, uv 0.13.14, Node 22.20 / npm 11.6.
- Home Wi-Fi is set to **Public** → must switch to Private before Phase 3 (phone access). Tailscale is installed.
- 4 GB VRAM is small: if demucs or crepe run out of GPU memory, use smaller chunks / batch size before falling back to CPU.

| Part | Tool | Notes |
|---|---|---|
| Search + download | `yt-dlp[default]` (Python) + Deno | Search: `ytsearch8:<name>` with flat extraction → id, title, channel, duration. Thumbnail: `https://i.ytimg.com/vi/<id>/mqdefault.jpg`. yt-dlp needs a JavaScript runtime for YouTube (Deno by default; or Node via `--js-runtimes node`). If downloads break, **update yt-dlp first** |
| Audio conversion | `ffmpeg` | `winget install Gyan.FFmpeg` |
| Split voice / music | `demucs` 4.1 (model `htdemucs`, two stems) | Gives `vocals.wav` + `no_vocals.wav` (→ `music.wav`). Tested OK with PyTorch 2.15; saves WAV with its own encoder. If bleed is bad: try a Roformer model via `audio-separator` (ask first) |
| Pitch detection | `torchcrepe` | `full` model on GPU, same model for singer and user. `tiny` only as CPU fallback |
| Brain maths | `numpy`, `scipy`, `librosa` (DTW, chroma), `soundfile` | |
| Key shift (website) | `signalsmith-stretch` 1.3.2 (MIT, WASM audio worklet) | Live in the browser, `frontend/public/vendor/`. Since 2026-12-15; see decisions log |
| Key shift (CLI, tests) | `pylibrb` (Rubber Band library, R3 engine `ENGINE_FINER`) | `pip install`, has Windows wheels, tested OK. Fallback: `pyrubberband` + `rubberband.exe` with `--fine` |
| Backend | Python 3.12 + FastAPI | Env with `uv`. PyTorch CUDA build from `download.pytorch.org` |
| Frontend | Next.js (TypeScript) | Keep it minimal. Next.js `rewrites` forward `/api/*` to FastAPI, so the phone uses one address |
| Recording in browser | MediaRecorder API | Android/desktop Chrome: webm/opus. iPhone: mp4/aac. Backend converts any format with ffmpeg |
| HTTPS for phones | `mkcert` | Browsers only allow the mic on `https://` or `localhost`. Make a cert for the laptop's Wi-Fi IP |

**Legal note:** downloading from YouTube with yt-dlp is against YouTube's terms. This project is for **personal use only** — do not host it publicly. The GitHub repo is public: **never commit songs or voice recordings** (`data/` is gitignored).

---

## 5. Folder structure

```
karaoke_key_finder/
├── CLAUDE.md
├── backend/
│   ├── pipeline/
│   │   ├── download.py        # Step 1–2: search + download
│   │   ├── separate.py        # Step 3
│   │   ├── pitch.py           # Step 4 + 7
│   │   ├── section.py         # Step 5
│   │   ├── compare.py         # Step 8 (the "brain")
│   │   ├── shift.py           # Step 10
│   │   └── karaoke_source.py  # Step 1.8: use an existing karaoke track
│   ├── cli.py                 # Run the whole pipeline from terminal
│   ├── api.py                 # FastAPI
│   └── tests/
├── frontend/                  # Next.js
├── scripts/                   # Setup scripts for Nathan's Windows laptop
├── research/                  # Review experiments (simulations, benchmarks) — not app code
└── data/                      # Cache, gitignored
    └── songs/<youtube_video_id>/
        ├── meta.json          # title, channel, duration, thumbnail
        ├── original.wav
        ├── vocals.wav
        ├── music.wav
        ├── singer_pitch.npz
        ├── section.json
        ├── section_clip.wav
        └── karaoke_<shift>.mp3
```

**Caching rule:** steps 2–5 are slow the first time. Save results per song in `data/songs/<youtube_video_id>/`. Use the **video ID**, not the typed name ("Chúng ta của hiện tại" and "chung ta cua hien tai" are the same song). If the files exist, skip those steps.

**Expected speed:** with the RTX 3050, probably under ~1 min per song (measure in Step 0.2). CPU-only measurements (4-core CPU): demucs ~24 s per minute of audio, crepe `full` ~72 s per minute, crepe `tiny` ~5 s per minute.

---

## 6. Algorithm details (important — correctness)

### 6.1 Pitch reading (`pitch.py`)
- Load audio as **mono, 16 kHz**, as a torch tensor of shape `(1, N)`.
- `torchcrepe.predict(audio, 16000, hop_length=160, fmin=65, fmax=1050, model="full", return_periodicity=True, device=...)` → 1 pitch value every 10 ms. Use `device="cuda"` when available.
- With `pad=True` (default) torchcrepe returns `N/160 + 1` frames — trim array lengths before comparing.
- Smooth with a median filter (~5 frames) **before** removing frames, so the filter does not mix across gaps.
- Keep only frames where `periodicity > 0.5` (= "someone is clearly singing here"). Other frames = silence/noise → `NaN`.
- Convert Hz → MIDI note number: `midi = 69 + 12 * log2(f / 440)`. (1 MIDI number = 1 semitone.)
- Speed: skip long silent parts of `vocals.wav` (low energy) before running crepe.
- Singer only: drop notes more than 30 dB below the song's loud singing (`drop_quiet`) — demucs leftovers, see decisions log 2026-12-15.

### 6.2 Find the hardest part (`section.py`)
- Slide a **15-second window** over the singer's pitch, moving 1 second each time.
- Skip windows where less than 50% of frames have singing, and windows that do not start with singing (> 1 s of silence first). (Was 40%; changed after the first real test, see decisions log 2026-12-13.)
- Score each window by the **90th percentile** of its MIDI notes (= "how high the high notes are", ignoring rare glitches).
- The highest / lowest held notes are checked for octave misreads first (`pitch.fix_octaves`), see decisions log 2026-12-15.
- The lowest part is the mirror (`lowest_part`). The user never has to know which part is highest or lowest.
- Pick the highest-scoring window. Save start/end time in `section.json` and cut `section_clip.wav` from the **original** song (so the user hears the melody before singing it alone).
- **Check in Step 1.3:** demucs puts ALL voices (lead + harmonies + ad-libs) in `vocals.wav`. In a chorus, crepe may jump to a high backing voice and think it is the melody. Look at the pitch plot on real Vpop songs. If this is a problem, ask Nathan before adding a lead-vocal model.

### 6.3 Compare singer vs user (`compare.py`) — the BRAIN

The user sings **alone, without music**. So their tempo and timing differ from the singer's, they may start late or stop early, they may drift off pitch, and they may sing one octave lower. The brain must ignore timing and octave, and find the key shift.

**Since 2026-12-15 (see decisions log) `compare.py` differs from the first plan below:** half steps (−5.5 is an answer,
`between`), a neighbour key is no rival in the gap, limits 0.42 / 0.12, Method B is only reported, and when the offered
part does not fit, the whole song is searched (`song.find_key`).

**Main method — "DTW + try all 12 shifts"** (transposition-invariant subsequence DTW):
1. Singer: pitch of the section, plus ~5 s margin on each side. User: pitch of the recording.
2. Downsample both to 50 ms frames (median), drop silent frames.
3. For each shift `k` in −6 … +5:
   - cost matrix `C[i, j] = min(|circ(user[i] − singer[j] − k)|, 2)`, where `circ(x) = ((x + 6) mod 12) − 6` (octave-free distance; the cap of 2 ignores glitches)
   - `D, wp = librosa.sequence.dtw(C=C, subseq=True)` → the user's whole recording can match any part of the singer's section
   - score = `D[-1, :].min() / len(wp)`
4. Shift = the `k` with the lowest score. Octave folding is built in: a man singing a female song one octave lower is fine, not a key change. Result is always in −6 … +5.

**Confidence** — if any check fails → "low confidence, please sing again":
- The best score is low enough (= the user sang the right part, roughly in tune). Calibrate the threshold on real recordings.
- Clear winner: the gap between the best and 2nd-best shift is big enough.
- Backup check, **Method B** (pitch-class histogram): build a 12-bin histogram of `midi % 12` for singer and user, try all 12 rotations, best rotation = shift. It must agree with DTW within ±1 semitone, measured **circularly** (+5 and −6 are only 1 apart). Method B alone is not trusted: pentatonic melodies (common in Vpop) look 74% similar after a 5- or 7-step rotation.

**Do not use** `median(user) − median(singer)` (the old Method A) as the answer. It breaks when the user sings only part of the section (simulation: 55% exact, DTW: 98%).

### 6.3b Recording rules (correctness)
- **Nothing plays while recording.** The app plays the hard part once, then the user sings alone. So no headphones are needed, and the original singer never leaks into the mic.
- Tell the user: "Sing it in the key that feels natural for YOU. It does not need to match the singer." Allow "Record again".
- Request the mic with `echoCancellation: false, noiseSuppression: false, autoGainControl: false` (these call-filters bend a singing voice).
- Record up to ~20 s. Accept any format (webm on Android/desktop, mp4 on iPhone): `ffmpeg -i rec.<ext> -ac 1 -ar 16000 rec.wav`.
- For listening, wired earphones are better than Bluetooth (Bluetooth earbuds often drop to low-quality "call mode" when the mic is on).

### 6.3c Song choice (correctness)
Same layout as Nathan's friends' app Karaoke Now (karaokenow.co) — copy the layout idea, not their code or branding:
- **One input:** placeholder "Search YouTube or paste a link" + a **Search** button. Enter also searches. If the text is a YouTube link, skip the search and use that video.
- **Results:** a vertical list directly under the input, top **8** results. Each row:
  - small 16:9 **thumbnail** on the left (people remember the official MV thumbnail better than the title text), with the **duration** as a small dark badge in its bottom-right corner (e.g. `5:03`)
  - **title** in bold on one line, cut with "…" if too long
  - **channel** name below, smaller and grey
- **Long video hint:** if a result is longer than **7 minutes**, show a small amber line in that row: "Long video — may include a story part. An Audio version is faster." (Example: the official MV of "Chúng ta của hiện tại" is 14:51; the Audio upload is 5:03.) The user can still pick it.
- The user taps a row → that video is chosen. Same list on phone, just narrower.
- Live versions and remixes can be in a different key — the thumbnail and channel help the user pick the official one.
- One yt-dlp search takes ~1–3 s → show a small loading state.

### 6.3d Known risk + backup plan
Singing alone fixes the "copying the music" problem of singing along. Two human risks remain:
- **Memory pull:** right after hearing the part (or for a song they know very well), people often sing close to the original key, even if it is too high for them.
- **Starting note:** people choose the key from the first notes, then strain on the high notes.

The comfort check (6.4) catches these. The real test (Phase 1) shows if they are a real problem. **Backup plan** if the real test fails: a 20-second voice check (lowest + highest comfortable note), then fit the song's note range into the user's range (the idea behind range-matching apps like Singing Carrots). Record this voice check during the real test, so the data is ready.

### 6.3e Voice check + key fit (`voice.py`, built 2026-12-15)
- Once per phone (localStorage; nothing is saved on the laptop): hold one easy low note and one easy high note.
- `song_range`: the song's lowest / highest held notes (2% / 98% of the held time), where those parts are, and a key lift
  near the end. Cached in `range.json`.
- `fit`: the keys where both ends stay inside the voice. The sung key is kept when it fits (`agree`), else the nearest key
  that fits (`move`); unclear recording → the middle (`voice_only`); song too wide → a compromise, high notes first (`too_wide`).
- The player has "Highest part" / "Lowest part" buttons: the real test is to sing those two in the new key.

### 6.4 Comfort check
- Ask: **Too high / Just right / Too low** → shift −1 / done / +1, then the user can sing or listen again. Also manual −/+ buttons.

### 6.5 Key shift (`shift.py`)
**Website: live since 2026-12-15** (`frontend/lib/useLiveTrack.ts`); the backend serves each track once, unshifted
(`GET /songs/{id}/track?source=...`). The rest of this section is the CLI (and the tests), which still make files.
- `pylibrb.RubberBandStretcher` with `Option.PROCESS_OFFLINE | Option.ENGINE_FINER` (R3), `pitch_scale = 2 ** (shift / 12)`, on `music.wav`. Keep stereo and the original sample rate. Output has the same length (tested).
- `pylibrb` accepts at most 524,288 samples (~12 s) per call → feed the song in chunks (`set_max_process_size`, `study` all chunks, then `process` all chunks, then `retrieve_available` until `is_done()`). Tested: correct pitch, same length.
- Speed (4-core CPU, measured): R3 ~26 s per 4.5-min song, R2 (`ENGINE_FASTER`) ~8 s.
- Warn the user if `|shift| > 4`: quality may sound less natural.
- Save as MP3 (~5 MB) for the phone, not WAV (~40 MB). Cache each shift.
- Quick mode: after making the chosen shift, make the shift ±1 in the background, so pressing −/+ is instant.

### 6.6 Use an existing karaoke track (Step 1.8 — after the core works)
Nathan's idea: demucs leaves some vocal bleed in `music.wav`. If YouTube has a karaoke/beat version of the song, shift **that** instead.
- Search "`<song name>` karaoke" → same thumbnail picker → the user taps one, or "None — use the separated music".
- The karaoke track may be in a different key (Tone Nam / Tone Nữ / hạ tone), with a different intro or tempo. The brain must measure its key against the original:
  - Compare the chroma (the 12-note harmony profile) of the karaoke track with the original's `music.wav`. Try all 12 rotations; the best rotation = `karaoke_offset` (cover-song research calls this the "optimal transposition index"). Also correct small tuning differences (re-uploads are sometimes pitched slightly).
  - If the similarity is low → warn "this may be a different song or arrangement".
  - Do not trust words in the title ("Tone Nam") for the key — measure the audio.
- Final shift for the karaoke track = `circ(user_shift − karaoke_offset)`. Example: the karaoke video is 4 steps lower than the original (offset −4), Nathan needs −3 vs the original → shift the karaoke track by +1.
- Fallback: the separated `music.wav`.

---

## 7. Build plan (small steps)

### Phase 0 — Setup (Windows laptop)
- **Step 0.0** Review and update this brief. (Done 2026-12-11.)
- **Step 0.1** (Done 2026-12-11, results in section 4.) Check Windows version and GPU driver (`nvidia-smi`). Install tools with `winget`: Git (`Git.Git`), ffmpeg (`Gyan.FFmpeg`), Deno (`DenoLand.Deno`), mkcert (`FiloSottile.mkcert`), uv (`astral-sh.uv`), Node.js LTS (`OpenJS.NodeJS.LTS`). Script: `scripts/setup_step01.ps1` (Nathan runs it, pastes the report back; cloud sessions cannot run commands on the laptop).
- **Step 0.2** Create the Python 3.12 env with uv. Install PyTorch with CUDA (pick the CUDA index that matches `nvidia-smi`), then the packages. Check that `demucs` and `torchcrepe` run on the GPU. Measure the time for one song.
- **Step 0.3** Create the folder structure and `.gitignore` (ignore `data/`, recordings, `.venv/`, `node_modules/`).

### Phase 1 — Core pipeline as a CLI (no website yet)
- **Step 1.1** `download.py`: search (top results) + download by video ID → `original.wav` + `meta.json`.
- **Step 1.2** `separate.py`: `original.wav` → `vocals.wav` + `music.wav`. Listen to the vocal bleed on 3 songs.
- **Step 1.3** `pitch.py`: wav → MIDI pitch array (+ save `singer_pitch.npz`). Make a quick plot of the pitch curve so I can see it. Check backing vocals (6.2).
- **Step 1.4** `section.py`: find the hardest 15 s → `section.json` + `section_clip.wav`.
- **Step 1.5** `compare.py`: DTW brain + confidence (6.3).
- **Step 1.6** `shift.py`: `music.wav` + shift → `karaoke_<shift>.mp3`.
- **Step 1.7** `cli.py`: `python cli.py search "Song name"` prints results with video IDs; `python cli.py run <video_id or link> --recording me.wav` runs everything and prints the result; `python cli.py quick <video_id or link> --shift -2` = Quick mode (download + shift only, works as soon as Steps 1.1 and 1.6 are done).
- **Step 1.8** `karaoke_source.py` (6.6) — only after the Phase 1 tests pass.

### Phase 1 tests (do these before any website)
Three levels, in `backend/tests/` with pytest:
1. **Fast math tests** (no audio): `circ`, circular difference, and the DTW brain on synthetic pitch curves with a random key, tempo 0.8–1.2×, pitch drift, partial singing and octave jumps → must be ≥ 95% exact.
2. **Synthetic audio tests:** render voice-like tones → crepe → brain.
3. **Real-song tests** (slow; use cached songs; skip if missing), on at least 3 songs:
   - Shift the singer's section by −3 with rubberband, use it as the "user" → answer **−3**.
   - Shift by −15 (octave + 3 lower) → answer **−3** (octave folding works).
   - Shift by +2 → answer **+2**.
   - Repeat after time-stretching the "user" (0.85× and 1.15×) and cutting its first 3 s → same answers (simulates singing alone).

**Real test (decision gate):** I sing 5 Vpop songs I know well, alone, no music. **First** I find my comfortable key by hand (YouTube + Transpose Chrome extension) and write it down, before seeing the app's answer. I also record the 20-s voice check (6.3d). Target: app result within **±1 semitone** on at least 4 of 5 songs. If it fails → discuss the backup plan before Phase 2.

### Phase 2 — Backend API (FastAPI)
- `GET /search?q=...` → top 8 results (video_id, title, channel, duration, thumbnail URL). If `q` is a YouTube link → return just that video.
- `POST /songs` {video_id} → process steps 2–5 in the background (cached), return song id.
- `GET /songs/{id}/status` → current step + progress.
- `GET /songs/{id}/section_clip` → audio of the part to sing.
- `POST /songs/{id}/recording` (any audio format) → steps 7–8, return shift + confidence.
- `GET /songs/{id}/track?source=music|original|<karaoke id>` → the track in its own key as MP3; the browser shifts it live.
- Quick mode: `POST /quick` {video_id} → download only (cached). Then `GET /songs/{id}/track?source=original`.
- Step 1.8: `POST /songs/{id}/karaoke_source` {video_id}.
- One heavy job at a time (a simple lock). No queue system needed for MVP.

### Phase 3 — Frontend (Next.js, minimal)
One page, 4 screens:
1. Search box + results list (6.3c) → tap the right video → choose **"I know my shift"** (Quick mode: −/+ buttons → straight to screen 4) or **"Find my key"** → "Processing…" (show progress)
2. Listen to the hard part once → "Record" → sing it alone → "Done" (or "Record again")
3. Show result: "Your key: −3" + confidence + **Too high / Just right / Too low** + −/+ buttons
4. Audio player with the karaoke track in my key

Must work on a phone browser on the same Wi-Fi as the laptop:
- HTTPS: mkcert certificate for the laptop's Wi-Fi IP. Each phone accepts the browser warning once.
- Next.js `rewrites` forward `/api/*` to FastAPI, so the phone talks to one address only.
- Windows: set the Wi-Fi network to "Private" and allow the port in Windows Firewall.

### Phase 4 — Real-world test with friends
- Test with my friends' voices (different men and women).
- Write down results and problems in `NOTES.md`.

---

## 8. Definition of done (MVP)
- I type a Vpop song name, tap the right video, sing 15 seconds alone, and get a karaoke track in my key.
- All tests pass.
- Real test: within ±1 semitone on 4 of 5 songs.

---

## 9. Decisions log (why the plan looks like this)

**2026-12-11 — review before coding.** Checked in a test environment (Linux, Python 3.12, 4-core CPU, no GPU):
- `torchcrepe` API, `demucs` 4.1 with PyTorch 2.15, Rubber Band R3 (`--fine`), `pylibrb` (R3, Windows wheels): all work.
- `yt-dlp` now needs a JavaScript runtime for YouTube.
- CPU speed is slow (crepe `full` ~5 min per song) → use the RTX 3050.
- **Singing along with the music was rejected:** people copy the music's key, so it measures copying, not comfort. Nathan's intention was always to sing alone; the old 6.2 and 6.3b wording made it read like singing along.
- **Brain = DTW + 12 shifts.** Simulation of 300 fake singers singing alone (random key, tempo 0.8–1.2×, drift, partial singing): median difference 55% exact, histogram 82%, DTW 98% exact and 100% within ±1.
- Phone mic needs HTTPS (browsers block the mic on plain `http://`, except `localhost`).
- Thumbnail search and "shift an existing karaoke track" are Nathan's ideas (added to the plan).
- Quick mode (Nathan's idea): shift a karaoke video the user already chose by a number they pick. Most common real use; cheap because it reuses `download.py` + `shift.py`.

**2026-12-13 — the highest part can be a wordless ad-lib.** Nathan found it on "Đừng hỏi em" (Mỹ Tâm): 3:24–3:39 is "ngân" with no lyrics. Tested an automatic "lyrics check" (vocal onsets per second) on 12 songs: it caught the ad-libs in "Đại minh tinh" and "Hoa nở không màu" but missed "Đừng hỏi em" (a long ngân looks like one long held word), and it moved the part in other songs too. Too fragile → not shipped. Instead: section.json keeps the top 3 non-overlapping high parts (`candidates`), and the website lets the user tap another part (`POST /songs/{id}/section`). A reliable automatic fix would need lyric transcription (e.g. Whisper) — ask first.

**2026-12-13 — CREPE and demucs verified.** Known-answer tests (synthetic voice, CREPE vs pYIN, demucs remix of singer A + music B): CREPE 98–99.5% within 50 cents; CREPE/pYIN agree 94–100%; key right in 18/18 remix cases. Octave slips (0–5%) exist but the brain folds octaves. Details: `research/verify_models_results.md`.

**2026-12-13 — lyrics under the player (Nathan's request after his first real test).** Lyrics come from LRCLIB
(free, time-stamped lines). Automatic timing was tested on 13 songs and **not shipped**: matching lyric lines to the
singer's pauses (CREPE) or to the big breaks (vocal energy) was right on ballads but wrong on dense songs (Sơn Tùng's
vocals almost never pause: backing voices + echo), and lyrics of a *different* song scored as high as the right ones,
so the app could not know when it was wrong. Instead: the user taps the line being sung once, then the LRC times move
the highlight (line wipe) with the music; saved per video + track. Options list ("Wrong song?") because the same name can
be another song; options with the artist in the video title come first. Word-by-word timing for every video would need
Whisper (speech-to-text) on vocals.wav — ask first.

**2026-12-13 — first real test (Nathan, "Xin lỗi", Tuấn Ngọc live): key 0, as he expected.** But 2 of the 3 offered parts
were bad: 0:03–0:18 was the singer *talking* (CREPE reads speech as notes) and 0:33–0:48 began with ~5 s of silence.
Both had only ~41% "singing" (rule was ≥ 40%). Held-note share could not separate talking from singing (0.53 vs
0.50–0.89 on sung parts), so the fix is simpler: a part needs ≥ 50% singing and must start with singing (≤ 1 s of
silence). On 13 songs this changed only the sparse/silent-start parts (9 songs identical); "Xin lỗi" now offers 0:53
first. Saved parts made by the old rule are redone (`section.json` "rule": 2); a part the user picked is kept.
Real-song test: the "−15" octave case now uses +9 for low songs (−15 put "Xin lỗi" at MIDI 30–44, below any voice
and below CREPE's 65 Hz; the app had answered "not confident" there, never a confident wrong key).

**2026-12-15 — "ghost notes" from near-silent leftovers.** On "Vệt nắng cuối trời" the first offered part (4:13) had its
"highest notes" at −43 dB: demucs leaves tiny bits of other instruments in `vocals.wav` and CREPE reads them as clear
notes. Fix: singer notes > 30 dB below the loud level (95th percentile of the sung frames) are dropped (`pitch.drop_quiet`,
`gate_db` in singer_pitch.npz; old files are filtered without a new CREPE run; section rule 3). −30 was chosen on 17 songs:
it removes 1–6.5% of the notes and changes the first part only on "Vệt nắng"; −20 starts to cut real singing.
**Not fixed:** octave slips at normal loudness ("Giấc mơ có thật" 3:27 and 4:10 read A5 where pYIN reads A4). The key is safe
(octaves are folded) but the part choice and the "top note" text can be wrong.

**Nathan's 5 test songs:** Xin lỗi (Tuấn Ngọc), Rời bỏ (Voi Bản Đôn, Nuy-vXGHGkA, part 3:42), Chia cách bình yên (Quốc Thiên,
4iXdpA2eTlw, part 2:18), Vệt nắng cuối trời (Hoàng Bách, 8s7R42AePU8, part 3:29), Giấc mơ có thật (Lệ Quyên, q0AI6ssruDM,
part 1:44). Parts set by hand on 3 of them (both pitch readers agree, loud, dense singing). "Xin lỗi" result: key 0 as he
expected, but the app said **not confident** (best score 0.41, gap 0.11; the limit is 0.12) → use it to calibrate.

**2026-12-15 — complete lyrics, one tap for the whole song (Nathan's request).** He had to tap again at every verse. Causes:
LRCLIB has many versions of one song and the app took a poor one ("Chia cách bình yên": 24 lines, last chorus missing, a
37-line one existed; "Vệt nắng cuối trời": a version without times), and some versions come from a release with another
break length (10.3 s on "Chia cách"). `lyrics_fit.py` now scores each version against the singer's notes (singing covered by
lines), leaves out intro lines not sung here, and corrects a break when the repeated chorus melody shows it (`steps`).
The user still taps once (the start is only a hint, `guess`); a tap on the wrong copy of a repeated line is corrected.
Checked by melody on 17 songs: repeats within 0.5 s on 11. Not provable on 6 (no clear repeat, e.g. "Rời bỏ", "Giấc mơ có thật",
both "Xin lỗi"). "Xin lỗi" (Quốc Thiên) probably still needs a second tap: its repeat is 30 s later than in the lyrics,
more than the 20 s search (a wider search matched the wrong chorus). Karaoke videos have no singer to compare with: there the
version with the most words wins and breaks are not corrected.

**2026-12-15 — live key change + karaoke video on screen (Nathan's request).** Both ideas come from his friend's repos
(home-karaoke, karaoke-now; written permission). Nathan compared Rubber Band files with live Signalsmith Stretch blind and
heard no difference, so the website now changes the key live: no 30–60 s wait, −/+ is heard at once. Measured in the browser:
−6, −3, −1, +2, +5 all exact. Our Rubber Band files were up to 65 ms off the original timing; Signalsmith 0 ms.
The karaoke video is YouTube's own player, muted (`KaraokeVideo.tsx`): only the picture, nothing downloaded. The sound must
still be downloaded: a web page cannot reach the sound inside YouTube's player. Two sounds are possible: the video's own music
(default, same timeline, offset 0) or the separated music + `video_offset` (`karaoke_source.py`: drum hits, 20 s windows vote for
one start offset). On 7 karaoke videos: the 5 with the original arrangement match 0.56–0.96, the 2 acoustic ones 0.02–0.03
(→ None, limit 0.3). Sync: within ~0.05 s by playing at 0.95×/1.05×, a jump if > 1.5 s off; back in step ~4 s after a seek.
Not tested yet: a real iPhone, and a video that starts with an ad.

**2026-12-15 — the key finder was reworked (Nathan: "after all, it is Karaoke Key Finder").** The old rules were "not
confident" on all 4 real recordings. Causes, measured:
- *Between two keys:* "Vệt nắng" was sung at −5.5. −5 and −6 both fit, and the gap rule called that doubt. Now half steps, and
  only keys ≥ 1.5 steps away are rivals.
- *Another part:* one "Xin lỗi" take fits 1:52, not the offered part. Now the whole song is searched when the offered part is
  not clear. The key is measured again at that place, because a song with a key lift fits two keys.
- *Key lift:* 4 of 17 songs go up near the end (Vệt nắng +1, Rời bỏ +2, Ước gì +1, Hoa nở không màu +1). The highest part sits
  there, so the voice check counts it. A key found on a late part and one found on an early part differ by the lift; both
  are right for the notes the user sang.
- *One take is not the best key:* two takes of one song were 3 steps apart. → voice check (6.3e).
Limits (score ≤ 0.42, gap ≥ 0.12): 3 of 4 real recordings pass, 0 of 61 wrong-song pairs (offered part and whole-song search).
**Only 4 recordings, and the limits were chosen on them** → check again with more voices.
Octave misreads: pYIN checks only the highest and lowest held notes; a second test (≥ 8 steps above its surroundings + clear
energy one octave lower) catches the ones where both readers are fooled ("Giấc mơ có thật": A5 → top note C#5).
Not tested yet: the voice check with a real person.
