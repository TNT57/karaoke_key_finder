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


def test_user_jobs_jump_ahead_of_prefetch():
    """A song the user asks for must not wait behind queued ±1 prefetch tracks; a prefetch the user
    then asks for moves to the front and still runs only once."""
    import threading
    gate, order = threading.Event(), []

    def blocker(key):
        gate.wait(10)

    def work(key):
        order.append(key)

    tag = str(time.time())
    api._start(f"t:{tag}:block", blocker)                     # keeps the worker busy
    time.sleep(0.2)
    api._start(f"t:{tag}:pre1", work, low=True)
    api._start(f"t:{tag}:pre2", work, low=True)
    api._start(f"t:{tag}:song", work)                         # user-requested
    api._start(f"t:{tag}:pre2", work)                         # user now wants pre2
    gate.set()
    t0 = time.time()
    while len(order) < 3 and time.time() - t0 < 10:
        time.sleep(0.05)
    time.sleep(0.3)
    assert order == [f"t:{tag}:song", f"t:{tag}:pre2", f"t:{tag}:pre1"], order
    assert api._job(f"t:{tag}:pre2")["state"] == "ready" and "_run" not in api._job(f"t:{tag}:pre2")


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
    notes = client.get(f"/songs/{vid}/notes")
    assert notes.status_code == 200, notes.text
    v = notes.json()
    assert len(v["part"]["notes"]) == 300                    # 15 s at 20 points per second
    assert v["histogram"] and v["high_note"] == st["section"]["high_note"]
    assert abs(len(v["overview"]["notes"]) / v["overview"]["fps"] - v["duration_s"]) < 1
    assert client.get("/songs/abcdefghij1/notes").status_code == 409


@needs_song
def test_user_can_pick_another_part():
    vid = SONGS[0]
    v = client.get(f"/songs/{vid}/notes").json()
    first = v["section"]
    saved = (SONGS_DIR / vid / "section.json").read_text(encoding="utf-8")
    cands = first["candidates"]
    assert len(cands) >= 2 and cands[0]["start_s"] == first["start_s"]
    try:
        r = client.post(f"/songs/{vid}/section", json={"start_s": cands[1]["start_s"]})
        assert r.status_code == 200, r.text
        v2 = r.json()
        assert v2["section"]["start_s"] == cands[1]["start_s"] and v2["section"]["chosen_by_user"]
        assert v2["part"]["start_s"] == cands[1]["start_s"] and len(v2["part"]["notes"]) == 300
        assert v2["section"]["candidates"] == cands                  # the list stays the same
        assert client.get(f"/songs/{vid}/status").json()["section"]["start_s"] == cands[1]["start_s"]
        assert client.post(f"/songs/{vid}/section", json={"start_s": -1}).status_code == 422
        assert client.post("/songs/abcdefghij1/section", json={"start_s": 0}).status_code == 409
    finally:  # other tests use this song's section: put the first part back
        client.post(f"/songs/{vid}/section", json={"start_s": first["start_s"]})
        (SONGS_DIR / vid / "section.json").write_text(saved, encoding="utf-8")   # not "picked by the user"
    assert client.get(f"/songs/{vid}/notes").json()["section"]["start_s"] == first["start_s"]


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
    for ext in (".wav", ".json"):      # a fake singer: do not mix it with the real recordings
        (SONGS_DIR / vid / "recordings" / body["recording"]).with_suffix(ext).unlink()
    assert body["shift"] == -3 and "Key -3" in body["room_hint"]
    ov = body["overlay"]
    assert ov["t0"] <= 0 and ov["part_s"] == 15 and len(ov["user"]) > 50
    assert all(ov["t0"] <= t <= ov["t0"] + len(ov["singer"]) / ov["fps"] for t, _ in ov["user"])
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
