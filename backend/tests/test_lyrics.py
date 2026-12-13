"""Lyrics (LRCLIB) — no network: the search is mocked."""
from fastapi.testclient import TestClient

import api
from pipeline import lyrics as L


def test_fold_and_title_parts():
    assert L.fold("Đừng Hỏi Em") == "dung hoi em"
    assert L.title_parts("NƠI NÀY CÓ ANH | OFFICIAL MUSIC VIDEO | SƠN TÙNG M-TP") == ["noi nay co anh", "son tung m tp"]
    assert L.title_parts("Karaoke Đừng Hỏi Em - Mỹ Tâm | Tone Nam")[:2] == ["dung hoi em", "my tam"]


def test_parse_lrc():
    lrc = "[00:12.50] Xin lỗi cơn mơ\n[00:15.00]\n[01:02.35][02:10.00] Điệp khúc"
    assert L.parse_lrc(lrc) == [(12.5, "Xin lỗi cơn mơ"), (15.0, ""), (62.35, "Điệp khúc"), (130.0, "Điệp khúc")]


def test_lookalike_letters_are_fixed():
    assert L._fix("Cô ta thật huу hoàng") == "Cô ta thật huy hoàng"     # Cyrillic у
    assert L._fix("Ϲhỉ là nỗi nhớ") == "Chỉ là nỗi nhớ"                  # Greek Ϲ


FAKE = [
    {"id": 1, "trackName": "Xin Lỗi", "artistName": "Nguyên Hà", "duration": 244, "instrumental": False,
     "syncedLyrics": "[00:10.00] Bài khác\n[00:12.00] Lời khác", "plainLyrics": "Bài khác\nLời khác"},
    {"id": 2, "trackName": "Xin Lỗi", "artistName": "Hà Anh Tuấn; Tuấn Ngọc", "duration": 291, "instrumental": False,
     "syncedLyrics": "[00:31.00] Xin lỗi cơn mơ vừa qua\n[00:34.00] Xin lỗi cơn đau vừa xa lạ", "plainLyrics": None},
    {"id": 3, "trackName": "Xin Lỗi", "artistName": "Tuấn Ngọc", "duration": 290, "instrumental": False,
     "syncedLyrics": "[00:30.00] Xin lỗi cơn mơ vừa qua\n[00:33.00] Xin lỗi cơn đau vừa xa lạ", "plainLyrics": None},
    {"id": 4, "trackName": "Một Bài Khác", "artistName": "Tuấn Ngọc", "duration": 200, "instrumental": False,
     "syncedLyrics": None, "plainLyrics": "Không phải bài này"},
]


def test_options_prefer_the_artist_and_drop_duplicates(monkeypatch):
    monkeypatch.setattr(L, "search", lambda q, timeout=12: FAKE)
    meta = {"title": "XIN LỖI - TUẤN NGỌC | MÂY SAIGON", "channel": "Mây Saigon Official", "duration": 291}
    opts = L.options(meta)
    # artist fully in the title first; same text as option 3 -> option 2 dropped; other song name -> not shown
    assert [o["id"] for o in opts] == [3, 1]
    assert opts[0]["synced"] and opts[0]["lines"][0] == {"t": 30.0, "text": "Xin lỗi cơn mơ vừa qua"}


def test_lyrics_endpoint(monkeypatch):
    client = TestClient(api.app)
    monkeypatch.setattr(api.download, "read_meta", lambda vid: None)
    assert client.get("/songs/abcdefghij1/lyrics").status_code == 409          # not downloaded yet

    monkeypatch.setattr(api.download, "read_meta", lambda vid: {"title": "x"})
    monkeypatch.setattr(api.lyrics, "song_lyrics", lambda vid: {"found": True, "options": [{"id": 9}]})
    r = client.get("/songs/abcdefghij1/lyrics")
    assert r.status_code == 200 and r.json()["options"][0]["id"] == 9


def test_network_failure_is_not_cached(monkeypatch, tmp_path):
    monkeypatch.setattr(L, "song_dir", lambda vid: tmp_path)
    monkeypatch.setattr(L, "read_meta", lambda vid: {"title": "Xin Lỗi - Tuấn Ngọc"})

    def down(q, timeout=12):
        raise OSError("offline")
    monkeypatch.setattr(L, "search", down)
    r = L.song_lyrics("abcdefghij1")
    assert not r["found"] and "not reachable" in r["reason"]
    assert not (tmp_path / "lyrics.json").exists()
