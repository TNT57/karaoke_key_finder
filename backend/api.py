"""Karaoke Key Finder — backend API (FastAPI).

Run (from the backend folder):
  ..\\.venv\\Scripts\\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8000

The Next.js frontend forwards /api/* here (rewrites), so the phone uses one address.
Long work (download + split, key shift, karaoke-source check) runs as background jobs:
the browser starts a job, then asks again until it is "ready". One heavy job at a time.
"""
import itertools
import queue
import re
import shutil
import tempfile
import threading
import time
import traceback
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from pipeline import download, karaoke_source, lyrics, shift, song, view
from pipeline.paths import song_dir

app = FastAPI(title="Karaoke Key Finder")

HEAVY = threading.Lock()                       # one heavy job at a time (GPU has 4 GB)
# Background jobs run one after another. Priority 0 = asked for by the user (prepare a song, make the
# track they want to hear); priority 1 = prefetch of the ±1 tracks. A new song never waits behind
# queued prefetches (it can still wait for the one job that is already running).
TASKS: queue.PriorityQueue = queue.PriorityQueue()
_SEQ = itertools.count()


def _worker():
    while True:
        _, _, run = TASKS.get()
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
        return {k: v for k, v in j.items() if not k.startswith("_")} if j else None


def _update(key: str, **kw) -> None:
    with JOBS_LOCK:
        JOBS.setdefault(key, {}).update(kw)


def _start(key: str, fn, *args, low: bool = False) -> dict:
    """Start a background job unless it is already queued/running. Returns its state.
    low=True: prefetch work that any user-requested job may jump ahead of."""
    def run():
        with JOBS_LOCK:
            if JOBS.get(key, {}).get("state") != "queued":
                return                      # already done by an earlier copy of this job
            JOBS[key]["state"] = "running"
        try:
            with HEAVY:
                result = fn(key, *args)
            _update(key, state="ready", step="ready", progress=1.0, result=result)
        except Exception as e:  # report to the browser, keep the server alive
            traceback.print_exc()
            _update(key, state="error", error=str(e) or e.__class__.__name__)

    with JOBS_LOCK:
        j = JOBS.get(key)
        if j and j["state"] in ("queued", "running"):
            if j["state"] == "queued" and j.get("low") and not low:
                # The user now wants a track that was only a prefetch: queue it again at the front.
                # run() checks the state, so whichever copy comes first does the work, once.
                j["low"] = False
                TASKS.put((0, next(_SEQ), j["_run"]))
            return {k: v for k, v in j.items() if not k.startswith("_")}
        JOBS[key] = {"state": "queued", "step": "waiting", "progress": 0.0, "error": None, "result": None,
                     "low": low, "_run": run}
        TASKS.put((1 if low else 0, next(_SEQ), run))
        return {k: v for k, v in JOBS[key].items() if not k.startswith("_")}


def _check_id(video_id: str) -> str:
    if not VIDEO_ID.match(video_id or ""):
        raise HTTPException(400, "Invalid YouTube video ID.")
    return video_id


def _check_shift(s: int) -> int:
    if abs(s) > song.MAX_SHIFT:
        raise HTTPException(400, f"Shift must be between -{song.MAX_SHIFT} and +{song.MAX_SHIFT}.")
    return s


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
@app.post("/songs/{video_id}/recording")
def recording(video_id: str, file: UploadFile = File(...)):
    vid = _check_id(video_id)
    if not song.is_prepared(vid):
        raise HTTPException(409, "Song not prepared yet.")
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
            with HEAVY:
                r = song.analyze(vid, dst)
        except RuntimeError as e:
            raise HTTPException(400, f"Could not read the recording: {e}")
    r["room_hint"] = room_hint(r["shift"])
    r["warn_large_shift"] = abs(r["shift"]) > shift.WARN_ABOVE
    return r


# ---------------------------------------------------------------- karaoke (shifted track)
class KaraokeIn(BaseModel):
    shift: int
    source: str = "music"      # "music" (separated) | "original" (Quick mode) | <karaoke video id>


def _karaoke_path(vid: str, s: int, source: str) -> Path:
    folder = song_dir(vid)
    if source == "music":
        return folder / shift.karaoke_name(s, "karaoke")
    if source == "original":
        return folder / shift.karaoke_name(s, "quick")
    return folder / shift.karaoke_name(s, f"ks_{source}")


def _make_karaoke(vid: str, s: int, source: str) -> Path:
    if source == "music":
        return song.karaoke(vid, s)
    if source == "original":
        return song.quick(vid, s)
    return karaoke_source.karaoke(vid, source, s)[0]


def _check_source(vid: str, source: str) -> str:
    folder = song_dir(vid)
    if source == "music":
        if not (folder / "music.wav").exists():
            raise HTTPException(409, "Song not prepared yet.")
    elif source == "original":
        if not (folder / "original.wav").exists():
            raise HTTPException(409, "Song not downloaded yet.")
    else:
        _check_id(source)
        if not (folder / f"karaoke_source_{source}.json").exists():
            raise HTTPException(409, "Karaoke track not measured yet.")
    return source


def _karaoke_job(key: str, vid: str, s: int, source: str, prefetch: bool):
    _update(key, step="shifting", progress=0.1)
    p = _make_karaoke(vid, s, source)
    if prefetch:  # make ±1 in the background so the −/+ buttons are instant
        for n in (s - 1, s + 1):
            if abs(n) <= song.MAX_SHIFT and not _karaoke_path(vid, n, source).exists():
                _start(f"karaoke:{vid}:{source}:{n}", _karaoke_job, vid, n, source, False, low=True)
    return {"file": p.name}


def _karaoke_url(vid: str, s: int, source: str) -> str:
    return f"/api/songs/{vid}/karaoke?shift={s}&source={source}"


@app.post("/songs/{video_id}/karaoke")
def start_karaoke(video_id: str, body: KaraokeIn):
    """Start (or check) making the shifted track. Call again until state == 'ready', then play url."""
    vid = _check_id(video_id)
    s = _check_shift(body.shift)
    source = _check_source(vid, body.source)
    extra = {"shift": s, "source": source, "url": _karaoke_url(vid, s, source), "room_hint": room_hint(s),
             "warn_large_shift": abs(s) > shift.WARN_ABOVE}
    key = f"karaoke:{vid}:{source}:{s}"
    if _karaoke_path(vid, s, source).exists():
        j = _job(key)
        if not j or j["state"] == "ready":
            # cached; still make sure the neighbours get made
            for n in (s - 1, s + 1):
                if abs(n) <= song.MAX_SHIFT and not _karaoke_path(vid, n, source).exists():
                    _start(f"karaoke:{vid}:{source}:{n}", _karaoke_job, vid, n, source, False, low=True)
            return {"state": "ready", "progress": 1.0, "error": None, **extra}
    j = _job(key)
    if j and j["state"] == "error":
        with JOBS_LOCK:
            JOBS.pop(key, None)       # allow a retry on the next call
        return {"state": "error", "progress": 0.0, "error": j["error"], **extra}
    j = _start(key, _karaoke_job, vid, s, source, True)
    return {"state": j["state"], "progress": j["progress"], "error": j["error"], **extra}


@app.get("/songs/{video_id}/karaoke")
def get_karaoke(video_id: str, shift_: int = Query(..., alias="shift"), source: str = "music"):
    """The shifted track as MP3 (made now if missing — the browser uses POST first)."""
    vid = _check_id(video_id)
    s = _check_shift(shift_)
    source = _check_source(vid, source)
    p = _karaoke_path(vid, s, source)
    if not p.exists():
        with HEAVY:
            p = _make_karaoke(vid, s, source)
    meta = download.read_meta(vid) or {}
    safe = re.sub(r"[^\w\- ]+", "", meta.get("title", vid), flags=re.UNICODE)[:60].strip() or vid
    return FileResponse(p, media_type="audio/mpeg", filename=f"{safe} ({s:+d}).mp3",
                        content_disposition_type="inline")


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
    if (song_dir(vid) / f"karaoke_source_{kid}.json").exists():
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
