"""Lyrics (LRCLIB) — no network: the search is mocked."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

import api
from pipeline import lyrics as L
from pipeline import lyrics_fit as F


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
    # right artist first (one of "A; B" is enough), then the length; another song with this name last;
    # other song name -> not shown; the same text with the same times -> once
    assert [o["id"] for o in opts] == [2, 3, 1]
    assert opts[0]["synced"] and opts[0]["lines"][0] == {"t": 31.0, "text": "Xin lỗi cơn mơ vừa qua"}


# --- a made-up song: verse, chorus, break, verse 2, chorus, chorus. One melody note per line, 4 s per line.
VERSE = ["sáng nay trời nhiều mây", "quán nhỏ bên sông vắng", "ly cà phê nguội dần", "ai đi ngang qua phố",
         "tiếng chuông xe leng keng", "bỗng thấy lòng bình yên"]
VERSE2 = ["chiều về mưa rơi mãi", "con đường dài hun hút", "chiếc ô xanh ngày ấy", "giờ ở nơi nào rồi"]
CHORUS = ["hát lên cùng nhau nhé", "dù mai có xa xôi", "bài ca này vẫn thế", "như ngọn đèn soi lối",
          "đừng quên mùa hè đó", "mình từng rất vui"]


def song(break_s, with_last_chorus=True, start=20.0):
    """-> lines with times, melody (MIDI per 10 ms) of that arrangement"""
    rng = np.random.default_rng(4)
    tune = {x: rng.integers(-5, 6, 4) + 60 for x in VERSE + VERSE2 + CHORUS}
    t, lines, spans = start, [], []
    for part, gap in ((VERSE, 0), (CHORUS, break_s), (VERSE2, 0), (CHORUS, 8), (CHORUS if with_last_chorus else [], 0)):
        for x in part:
            lines.append({"t": t, "text": x})
            spans.append((t, tune[x]))
            t += 4
        t += gap
    midi = np.full(int((t + 10) * 100), np.nan, np.float32)
    for a, notes in spans:
        for k, n in enumerate(notes):
            midi[int((a + k * 0.9) * 100):int((a + k * 0.9 + 0.8) * 100)] = n
    return lines, midi


def lrc(lines):
    return "\n".join(f"[{int(x['t'] // 60):02d}:{x['t'] % 60:05.2f}] {x['text']}" for x in lines)


def version(id, lines, artist="Ca Sĩ", duration=150):
    return {"id": id, "trackName": "Bài Hát", "artistName": artist, "duration": duration, "syncedLyrics": lrc(lines)}


META = {"title": "Bài Hát - Ca Sĩ", "channel": "", "duration": 190}


def test_complete_version_wins_over_one_without_the_last_chorus(monkeypatch):
    full, midi = song(12)
    cut, _ = song(12, with_last_chorus=False)
    # the cut one even has the better-looking length
    monkeypatch.setattr(L, "search", lambda q, timeout=12: [version(1, cut, duration=190), version(2, full)])
    for notes in (midi, None):                                  # with the singer's notes, and for a karaoke video
        opts = L.options(META, notes)
        assert [o["id"] for o in opts] == [2, 1]
        assert len(opts[0]["lines"]) == len(VERSE + VERSE2) + 3 * len(CHORUS)


@pytest.mark.parametrize("other_break", [12, 24, 5])
def test_one_tap_holds_when_the_break_has_another_length(other_break):
    lines, _ = song(12)
    truth, midi = song(other_break, start=47.0)
    steps = F.find_steps(lines, midi, L.fold)
    late = [b["t"] - a for a, b in zip(F.moved(lines, steps), truth)]
    assert max(late) - min(late) < 0.5                          # one offset for every line
    assert bool(steps) == (other_break != 12)
    score, off = F.fit(lines, F.singing(midi), steps)
    assert score > 0.8 and abs(off - 27) <= 5                   # a hint only: the website allows 10 s


def test_intro_that_is_not_sung_here_is_left_out():
    lines, midi = song(12, start=20.0)
    intro = [{"t": 1.0 + 3 * k, "text": x} for k, x in enumerate(CHORUS[:3])]
    assert F.drop_unsung_intro(intro + lines, F.singing(midi), L.fold) == lines
    assert F.drop_unsung_intro(lines, F.singing(midi), L.fold) == lines


def test_old_saved_lyrics_are_looked_up_again(monkeypatch, tmp_path):
    monkeypatch.setattr(L, "song_dir", lambda vid: tmp_path)
    monkeypatch.setattr(L, "read_meta", lambda vid: META)
    (tmp_path / "lyrics.json").write_text('{"found": true, "options": [{"id": 7}]}', encoding="utf-8")

    def down(q, timeout=12):
        raise OSError("offline")
    monkeypatch.setattr(L, "search", down)
    assert L.song_lyrics("abcdefghij1")["options"][0]["id"] == 7          # offline: the old ones are better than nothing
    monkeypatch.setattr(L, "search", lambda q, timeout=12: [version(2, song(12)[0])])
    assert L.song_lyrics("abcdefghij1")["options"][0]["id"] == 2
    monkeypatch.setattr(L, "search", down)
    assert L.song_lyrics("abcdefghij1")["options"][0]["id"] == 2          # saved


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
