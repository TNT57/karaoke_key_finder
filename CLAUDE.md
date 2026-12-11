# Karaoke Key Finder — Project Brief for Claude Code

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
1. User types a song name
        ↓
2. App finds the official song on YouTube and downloads the audio
        ↓
3. App splits the song into: singer voice + music only
        ↓
4. App reads the singer's notes (pitch over time)
        ↓
5. App finds the hardest part (highest notes, usually the chorus)
        ↓
6. App plays that part → user sings it → app records (quiet room)
        ↓
7. App reads the user's notes
        ↓
8. App compares singer vs user → key shift in semitones (e.g. −3)
        ↓
9. App asks "Was that comfortable?" → if no, shift 1 more step lower
        ↓
10. App shifts the music-only track by that number
        ↓
11. App plays the karaoke track in the user's key 🎤
```

Output shown to the user:
- An **audio player** with the music already in their key (main output).
- A small note: "Key −3 → in a karaoke room, press Key ▼ 3 times".

### Out of scope for MVP (future features — do NOT build now)
- Noise removal for noisy recordings (MVP assumes a quiet room)
- Recognising the song from singing only (Shazam-style)
- Phone app (MVP is a website that works on phone browsers)
- User accounts, login, database, payments
- Searching YouTube for an existing karaoke video in the right key
- Lyrics display (optional later: Whisper can transcribe Vietnamese lyrics)

---

## 4. Tech stack

| Part | Tool | Notes |
|---|---|---|
| Find + download song | `yt-dlp` (Python package) | `ytsearch1:<song name> official` → audio only |
| Audio conversion | `ffmpeg` | Must be installed on the system |
| Split voice / music | `demucs` (model `htdemucs`, `--two-stems=vocals`) | Gives `vocals.wav` + `no_vocals.wav`. If install problems: fall back to `audio-separator` package |
| Pitch detection | `torchcrepe` | Same model for singer and user |
| Maths | `numpy`, `scipy`, `librosa`, `soundfile` | |
| Key shift | `pyrubberband` + `rubberband` CLI | Keeps speed the same. Use the high-quality R3 engine (`--fine`) if available |
| Backend | Python + FastAPI | |
| Frontend | Next.js (TypeScript) | I already know Next.js from the T3 stack. Keep it minimal |
| Recording in browser | MediaRecorder API | Records webm/opus → backend converts with ffmpeg to 16 kHz mono wav |
| Python env | `uv` (or venv) | |

**Legal note:** downloading from YouTube with yt-dlp is against YouTube's terms. This project is for **personal use only** — do not host it publicly.

---

## 5. Folder structure

```
karaoke-key/
├── CLAUDE.md
├── backend/
│   ├── pipeline/
│   │   ├── download.py     # Step 1–2
│   │   ├── separate.py     # Step 3
│   │   ├── pitch.py        # Step 4 + 7
│   │   ├── section.py      # Step 5
│   │   ├── compare.py      # Step 8 (the "brain")
│   │   └── shift.py        # Step 10
│   ├── cli.py              # Run the whole pipeline from terminal
│   ├── api.py              # FastAPI
│   └── tests/
├── frontend/               # Next.js
└── data/                   # Cache, gitignored
    └── songs/<song-slug>/
        ├── original.wav
        ├── vocals.wav
        ├── music.wav
        ├── singer_pitch.npz
        ├── section.json
        └── section_clip.wav
```

**Caching rule:** steps 1–5 are slow (~1 min per song on CPU). Save results per song in `data/songs/<song-slug>/`. If the folder already has the files, skip those steps.

---

## 6. Algorithm details (important — correctness)

### 6.1 Pitch reading (`pitch.py`)
- Load audio as **mono, 16 kHz**.
- `torchcrepe.predict(audio, 16000, hop_length=160, fmin=65, fmax=1050, model="full", return_periodicity=True)` → 1 pitch value every 10 ms.
- Keep only frames where `periodicity > 0.5` (= "someone is clearly singing here"). Other frames = silence/noise → drop.
- Smooth with a median filter (~5 frames).
- Convert Hz → MIDI note number: `midi = 69 + 12 * log2(f / 440)`. (1 MIDI number = 1 semitone.)

### 6.2 Find the hardest part (`section.py`)
- Slide a **15-second window** over the singer's pitch, moving 1 second each time.
- Skip windows where less than 40% of frames have singing.
- Score each window by the **90th percentile** of its MIDI notes (= "how high the high notes are", ignoring rare glitches).
- Pick the highest-scoring window. Save start/end time in `section.json` and cut `section_clip.wav` from the **original** song (so the user hears the singer to sing along with).

### 6.3 Compare singer vs user (`compare.py`) — the BRAIN
Use **two methods** and check they agree:

- **Method A — median difference:**
  `raw = median(user_midi) − median(singer_midi_in_section)`
- **Method B — pitch-class histogram match:**
  Build a 12-bin histogram of `midi % 12` for singer and user (weighted by periodicity). Try all 12 rotations; the best-matching rotation is the shift. This method ignores rhythm and timing differences.

**Octave folding:** a man singing a female song is normally one octave (12 semitones) lower — that is fine, not a key change. So fold the shift into the range **−6 … +5**:
`shift = ((round(raw) + 6) % 12) − 6`

**Confidence:** if Method A (folded) and Method B differ by more than 1 semitone → mark result as **low confidence** and tell the user to record again. Measure the difference **circularly** (e.g. +5 and −6 are only 1 apart).

Final result = Method A folded (rounded to integer), plus confidence flag.

### 6.3b Recording rules (correctness)
- User must **wear headphones** while the clip plays. Otherwise the mic records the original singer and the app measures them, not the user. Show this clearly in the UI.
- Request the mic with `echoCancellation: false, noiseSuppression: false, autoGainControl: false` (these call-filters bend a singing voice).
- Convert with `ffmpeg -i rec.webm -ac 1 -ar 16000 rec.wav`.

### 6.3c Song choice (correctness)
- Live versions and remixes can be in a different key. Show the found video's title (and thumbnail) and let the user confirm, or let them paste a YouTube link instead.

### 6.4 Comfort check
- After the first result, ask the user: "Was that comfortable?"
- If **no** → suggest `shift − 1` (one step lower). Allow manual −/+ buttons too.

### 6.5 Key shift (`shift.py`)
- `pyrubberband.pitch_shift(y, sr, n_steps=shift)` on `music.wav` (keep stereo, keep original sample rate).
- Warn the user if `|shift| > 4`: quality may sound less natural.

---

## 7. Build plan (small steps)

### Phase 0 — Setup
- **Step 0.1** Check OS, install `ffmpeg` and `rubberband` CLI.
- **Step 0.2** Create the Python env and install packages. Check that `demucs` and `torchcrepe` run (use GPU if available, CPU is fine).
- **Step 0.3** Create the folder structure and `.gitignore` (ignore `data/`).

### Phase 1 — Core pipeline as a CLI (no website yet)
- **Step 1.1** `download.py`: song name → `original.wav`.
- **Step 1.2** `separate.py`: `original.wav` → `vocals.wav` + `music.wav`.
- **Step 1.3** `pitch.py`: wav → MIDI pitch array (+ save `singer_pitch.npz`). Make a quick plot of the pitch curve so I can see it.
- **Step 1.4** `section.py`: find the hardest 15 s → `section.json` + `section_clip.wav`.
- **Step 1.5** `compare.py`: singer section pitch + user recording pitch → shift + confidence.
- **Step 1.6** `shift.py`: `music.wav` + shift → `karaoke_<shift>.wav`.
- **Step 1.7** `cli.py`: `python cli.py "Song name" --recording me.wav` runs everything and prints the result.

### Phase 1 tests (do these before any website)
- **Synthetic test 1:** take the singer's `vocals.wav` section, shift it by −3 with rubberband, use it as the "user" → app must answer **−3**.
- **Synthetic test 2:** shift by −15 (octave + 3 lower) → app must answer **−3** (octave folding works).
- **Synthetic test 3:** shift by +2 → app must answer **+2**.
- Run these on at least 3 songs. Put them in `backend/tests/` with pytest.
- **Real test:** I sing 5 Vpop songs I know well. I also find my comfortable key by hand (YouTube + Transpose Chrome extension). Target: app result within **±1 semitone** on at least 4 of 5 songs.

### Phase 2 — Backend API (FastAPI)
- `POST /songs` {name} → process steps 1–5 (cached), return song id + section info.
- `GET /songs/{id}/section_clip` → audio of the part to sing.
- `POST /songs/{id}/recording` (audio file) → steps 7–8, return shift + confidence.
- `GET /songs/{id}/karaoke?shift=-3` → shifted music audio (cache each shift).
- Long jobs: a simple status endpoint is enough (no queue system needed for MVP).

### Phase 3 — Frontend (Next.js, minimal)
One page, 4 screens:
1. Type song name → "Processing…" (show progress)
2. Play the hard part → "Record" button → record → "Done"
3. Show result: "Your key: −3" + confidence + "Was that comfortable?" (Yes / No, go lower) + −/+ buttons
4. Audio player with the karaoke track in my key

Must work on a phone browser (microphone permission).

### Phase 4 — Real-world test with friends
- Test with my friends' voices (different men and women).
- Write down results and problems in `NOTES.md`.

---

## 8. Definition of done (MVP)
- I type a Vpop song name, sing 15 seconds, and get a karaoke track in my key.
- All synthetic tests pass.
- Real test: within ±1 semitone on 4 of 5 songs.
