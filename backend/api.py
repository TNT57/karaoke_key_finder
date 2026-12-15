"""Karaoke Key Finder — backend API (FastAPI).

Run (from the backend folder):
  ..\\.venv\\Scripts\\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8000

The Next.js frontend forwards /api/* here (rewrites), so the phone uses one address.
Long work (download + split, key shift, karaoke-source check) runs as background jobs:
the browser starts a job, then asks again until it is "ready". One heavy job at a time.
"""
import queue
import re
import shutil
import tempfile
import threading
import time
import traceback
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from pipeline import download, karaoke_source, lyrics, shift, song, view, voice
from pipeline.paths import song_dir

app = FastAPI(title="Karaoke Key Finder")

HEAVY = threading.Lock()                       # one heavy job at a time (GPU has 4 GB)
TASKS: queue.Queue = queue.Queue()             # background jobs run one after another


def _worker():
    while True:
        run = TASKS.get()
        try:
            run()
        finally:
            TASKS.task_done()


threading.Thread(target=_worker, daemon=True, name="kkf-worker").start()
JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()
VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
MAX_UPLOAD = 20 * 1024 * 1024


# ---------------------------------------------------------------- jobs
def _job(key: str) -> dict | None:
    with JOBS_LOCK:
        j = JOBS.get(key)
        return dict(j) if j else None


def _update(key: str, **kw) -> None:
    with JOBS_LOCK:
        JOBS.setdefault(key, {}).update(kw)


def _start(key: str, fn, *args) -> dict:
    """Start a background job unless it is already queued/running. Returns its state."""
    def run():
        _update(key, state="running")
        try:
            with HEAVY:
                result = fn(key, *args)
            _update(key, state="ready", step="ready", progress=1.0, result=result)
        except Exception as e:  # report to the browser, keep the server alive
            traceback.print_exc()
            _update(key, state="error", error=str(e) or e.__class__.__name__)

    with JOBS_LOCK:
        j = JOBS.get(key)
        if not j or j["state"] not in ("queued", "running"):
            j = JOBS[key] = {"state": "queued", "step": "waiting", "progress": 0.0, "error": None, "result": None}
            TASKS.put(run)
        return dict(j)


def _check_id(video_id: str) -> str:
    if not VIDEO_ID.match(video_id or ""):
        raise HTTPException(400, "Invalid YouTube video ID.")
    return video_id


def room_hint(s: int) -> str:
    if s == 0:
        return "Key 0 → in a karaoke room, keep the original key."
    arrow = "▼" if s < 0 else "▲"
    n = abs(s)
    return f"Key {s:+d} → in a karaoke room, press Key {arrow} {n} time{'s' if n > 1 else ''}."


# ---------------------------------------------------------------- search
@app.get("/search")
def search(q: str = Query(..., min_length=1, max_length=300)):
    try:
        return {"results": download.search(q)}
    except Exception as e:
        raise HTTPException(502, f"YouTube search failed: {e}")


# ---------------------------------------------------------------- prepare (full / quick)
class SongIn(BaseModel):
    video_id: str


def _prepare_job(key: str, video_id: str):
    """Also keeps a list of steps with their times, so the website can show what is happening."""
    steps: list[dict] = []
    t_last = [time.time()]

    def progress(step: str, frac: float):
        now = time.time()
        if steps and steps[-1]["state"] == "running":
            steps[-1].update(state="done", seconds=round(now - t_last[0], 1))
        if step != "ready":
            steps.append({"name": step, "state": "running", "seconds": None})
        t_last[0] = now
        _update(key, step=step, progress=round(frac, 3), steps=[dict(s) for s in steps])

    return song.prepare(video_id, progress=progress)


def _quick_job(key: str, video_id: str):
    return song.prepare_quick(video_id, progress=lambda step, frac: _update(key, step=step, progress=round(frac, 3)))


def _status(key: str, ready_check, ready_data) -> dict:
    j = _job(key)
    if j is None:
        if ready_check():
            return {"state": "ready", "step": "ready", "progress": 1.0, "error": None, **ready_data()}
        return {"state": "none", "step": None, "progress": 0.0, "error": None}
    out = {k: j[k] for k in ("state", "step", "progress", "error")}
    out["steps"] = j.get("steps", [])
    if j["state"] == "ready":
        out.update(ready_data())
    return out


def _song_data(video_id: str) -> dict:
    import json
    folder = song_dir(video_id)
    sec = folder / "section.json"
    return {"meta": download.read_meta(video_id),
            "section": json.loads(sec.read_text(encoding="utf-8")) if sec.exists() else None}


@app.post("/songs")
def create_song(body: SongIn):
    vid = _check_id(body.video_id)
    if song.is_prepared(vid):
        return {"song_id": vid, "state": "ready"}
    j = _start(f"prepare:{vid}", _prepare_job, vid)
    return {"song_id": vid, "state": j["state"]}


@app.get("/songs/{video_id}/status")
def song_status(video_id: str):
    vid = _check_id(video_id)
    return _status(f"prepare:{vid}", lambda: song.is_prepared(vid), lambda: _song_data(vid))


@app.post("/quick")
def create_quick(body: SongIn):
    vid = _check_id(body.video_id)
    if (song_dir(vid) / "original.wav").exists():
        return {"song_id": vid, "state": "ready"}
    j = _start(f"quick:{vid}", _quick_job, vid)
    return {"song_id": vid, "state": j["state"]}


@app.get("/quick/{video_id}/status")
def quick_status(video_id: str):
    vid = _check_id(video_id)
    return _status(f"quick:{vid}", lambda: (song_dir(vid) / "original.wav").exists(),
                   lambda: {"meta": download.read_meta(vid)})


class PartIn(BaseModel):
    start_s: float


@app.post("/songs/{video_id}/section")
def choose_section(video_id: str, body: PartIn):
    """The user picked another part to sing (the highest part is sometimes a wordless ad-lib).
    Returns the new chart data; the section clip and the next comparison use this part."""
    vid = _check_id(video_id)
    if not song.is_prepared(vid):
        raise HTTPException(409, "Song not prepared yet.")
    if not (0 <= body.start_s < 24 * 3600):
        raise HTTPException(422, "start_s out of range.")
    song.choose_part(vid, body.start_s)
    return view.song_view(vid)


@app.get("/songs/{video_id}/notes")
def song_notes(video_id: str):
    """Chart data: whole-song note line, the chosen part's notes, and seconds per note."""
    vid = _check_id(video_id)
    if not song.is_prepared(vid):
        raise HTTPException(409, "Song not prepared yet.")
    return view.song_view(vid)


@app.get("/songs/{video_id}/lyrics")
def song_lyrics(video_id: str):
    """Official lyrics (LRCLIB), several options best first. Works for prepared songs and Quick mode."""
    vid = _check_id(video_id)
    if download.read_meta(vid) is None:
        raise HTTPException(409, "Song not downloaded yet.")
    return lyrics.song_lyrics(vid)


@app.get("/songs/{video_id}/section_clip")
def section_clip(video_id: str):
    p = song_dir(_check_id(video_id)) / "section_clip.wav"
    if not p.exists():
        raise HTTPException(404, "Song not prepared yet.")
    return FileResponse(p, media_type="audio/wav")


# ---------------------------------------------------------------- recording -> key
@contextmanager
def _uploaded(file: UploadFile):
    """The uploaded recording as a temporary file (any audio format)."""
    suffix = Path(file.filename or "").suffix.lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,5}", suffix or ""):
        ctype = (file.content_type or "").split(";")[0]
        suffix = {"audio/webm": ".webm", "audio/mp4": ".mp4", "audio/ogg": ".ogg", "audio/wav": ".wav",
                  "audio/x-wav": ".wav", "audio/mpeg": ".mp3", "audio/aac": ".aac"}.get(ctype, ".bin")
    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp) / f"upload{suffix}"
        size = 0
        with dst.open("wb") as f:
            while chunk := file.file.read(1 << 20):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "Recording is too big (max 20 MB).")
                f.write(chunk)
        if size < 1000:
            raise HTTPException(400, "Recording is empty.")
        try:
            yield dst
        except RuntimeError as e:
            raise HTTPException(400, f"Could not read the recording: {e}")


def _check_voice(low: float, high: float) -> tuple[float, float]:
    if not (30 <= low < high <= 96 and voice.MIN_VOICE <= high - low <= voice.MAX_VOICE):
        raise HTTPException(422, "This voice check does not look right. Please do it again.")
    return low, high


@app.post("/voice")
def voice_check(file: UploadFile = File(...), which: Literal["low", "high"] = Form(...)):
    """Voice check: the lowest / highest comfortable note the user held. Nothing is saved on the laptop;
    the browser keeps the two notes."""
    with _uploaded(file) as rec, HEAVY:
        return song.read_voice(rec, which)


@app.post("/songs/{video_id}/recording")
def recording(video_id: str, file: UploadFile = File(...),
              voice_low: float | None = Form(None), voice_high: float | None = Form(None)):
    vid = _check_id(video_id)
    if not song.is_prepared(vid):
        raise HTTPException(409, "Song not prepared yet.")
    rng = _check_voice(voice_low, voice_high) if voice_low is not None and voice_high is not None else None
    with _uploaded(file) as rec, HEAVY:
        r = song.analyze(vid, rec, voice_range=rng)
    r["room_hint"] = room_hint(r["shift"])
    r["warn_large_shift"] = abs(r["shift"]) > shift.WARN_ABOVE
    return r


# ---------------------------------------------------------------- the music to play
TRACK_LOCK = threading.Lock()      # the browser may ask twice at once; make the MP3 once


@app.get("/songs/{video_id}/track")
def get_track(video_id: str, source: str = "music"):
    """The music in its own key, as MP3 (made on the first call, a few seconds). The browser changes the
    key live while it plays. source: "music" (separated) | "original" (Quick mode) | <karaoke video id>"""
    vid = _check_id(video_id)
    if source == "music":
        wav, name, missing = song_dir(vid) / "music.wav", "karaoke", "Song not prepared yet."
    elif source == "original":
        wav, name, missing = song_dir(vid) / "original.wav", "quick", "Song not downloaded yet."
    else:
        wav, name, missing = song_dir(_check_id(source)) / "original.wav", "quick", "Karaoke track not downloaded yet."
    if not wav.exists():
        raise HTTPException(409, missing)
    with TRACK_LOCK:
        mp3 = shift.shift_file(wav, 0, wav.parent / shift.karaoke_name(0, name))
    return FileResponse(mp3, media_type="audio/mpeg")


# ---------------------------------------------------------------- Step 1.8: existing karaoke track
def _ks_job(key: str, vid: str, kid: str):
    _update(key, step="downloading_karaoke", progress=0.1)
    return karaoke_source.measure(vid, kid)


@app.post("/songs/{video_id}/karaoke_source")
def start_karaoke_source(video_id: str, body: SongIn):
    """Measure an existing karaoke track's key vs the original. Call again until 'ready'."""
    vid = _check_id(video_id)
    kid = _check_id(body.video_id)
    if not (song_dir(vid) / "music.wav").exists():
        raise HTTPException(409, "Song not prepared yet.")
    key = f"ks:{vid}:{kid}"
    if karaoke_source.is_measured(vid, kid):
        return {"state": "ready", "progress": 1.0, "error": None, "result": karaoke_source.measure(vid, kid)}
    j = _job(key)
    if j and j["state"] == "error":
        with JOBS_LOCK:
            JOBS.pop(key, None)
        return {"state": "error", "progress": 0.0, "error": j["error"], "result": None}
    j = _start(key, _ks_job, vid, kid)
    return {"state": j["state"], "progress": j["progress"], "error": j["error"], "result": j["result"]}


@app.get("/health")
def health():
    import torch
    return {"ok": True, "cuda": torch.cuda.is_available(), "ffmpeg": bool(shutil.which("ffmpeg"))}
