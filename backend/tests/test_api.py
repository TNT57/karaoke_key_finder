"""Phase 2 — API tests with FastAPI's TestClient (uses cached songs; YouTube search is mocked)."""
import io
import json
import time

import librosa
import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

import api
from pipeline import audio, shift, song
from pipeline.paths import SONGS_DIR

client = TestClient(api.app)
SONGS = sorted(p.name for p in SONGS_DIR.glob("*") if p.is_dir() and song.is_prepared(p.name)) \
    if SONGS_DIR.exists() else []
needs_song = pytest.mark.skipif(not SONGS, reason="no prepared songs in data/songs")


def wait_ready(fn, timeout=240):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = fn()
        if r["state"] in ("ready", "error"):
            return r
        time.sleep(0.5)
    raise TimeoutError


def test_search_mocked(monkeypatch):
    fake = [{"video_id": "abcdefghij1", "title": "Song", "channel": "Ch", "duration": 303,
             "duration_text": "5:03", "thumbnail": "https://i.ytimg.com/vi/abcdefghij1/mqdefault.jpg",
             "long_video": False}]
    monkeypatch.setattr(api.download, "search", lambda q: fake)
    r = client.get("/search", params={"q": "chung ta"})
    assert r.status_code == 200 and r.json()["results"] == fake
    assert client.get("/search", params={"q": ""}).status_code == 422


def test_bad_inputs():
    assert client.post("/songs", json={"video_id": "../../etc"}).status_code == 400
    assert client.get("/songs/bad/status").status_code == 400
    assert client.post("/songs/abcdefghij1/karaoke", json={"shift": 2}).status_code == 409   # not prepared


@needs_song
def test_prepared_song_flow():
    vid = SONGS[0]
    r = client.post("/songs", json={"video_id": vid})
    assert r.status_code == 200 and r.json()["state"] == "ready"
    st = client.get(f"/songs/{vid}/status").json()
    assert st["state"] == "ready" and st["section"]["end_s"] - st["section"]["start_s"] == 15
    clip = client.get(f"/songs/{vid}/section_clip")
    assert clip.status_code == 200 and clip.headers["content-type"] == "audio/wav"
    assert client.post(f"/songs/{vid}/karaoke", json={"shift": 99}).status_code == 400


@needs_song
def test_recording_gives_key():
    vid = SONGS[0]
    sec = json.loads((SONGS_DIR / vid / "section.json").read_text(encoding="utf-8"))
    y, sr = audio.load(SONGS_DIR / vid / "vocals.wav")
    vox = y[int(sec["start_s"] * sr):int(sec["end_s"] * sr)].mean(axis=1)
    user = shift.shift_array(vox, sr, -3, time_ratio=1.1)[:, 0]
    user16 = librosa.resample(user, orig_sr=sr, target_sr=16000)
    buf = io.BytesIO()
    sf.write(buf, user16, 16000, format="WAV")
    r = client.post(f"/songs/{vid}/recording", files={"file": ("rec.wav", buf.getvalue(), "audio/wav")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["shift"] == -3 and "Key -3" in body["room_hint"]
    empty = client.post(f"/songs/{vid}/recording", files={"file": ("rec.webm", b"x" * 10, "audio/webm")})
    assert empty.status_code == 400


@needs_song
def test_karaoke_job_and_file():
    vid = SONGS[0]
    s = -3
    res = wait_ready(lambda: client.post(f"/songs/{vid}/karaoke", json={"shift": s, "source": "music"}).json())
    assert res["state"] == "ready", res
    mp3 = client.get(res["url"].removeprefix("/api"))
    assert mp3.status_code == 200 and mp3.headers["content-type"] == "audio/mpeg"
    assert len(mp3.content) > 1_000_000
    # range requests work (audio seeking on phones)
    part = client.get(res["url"].removeprefix("/api"), headers={"Range": "bytes=0-99"})
    assert part.status_code == 206 and len(part.content) == 100
