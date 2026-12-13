"""Lyrics for the player (Nathan's request 2026-12-13): the official lyrics, so the user can sing along.

Source: LRCLIB (https://lrclib.net, free, no key). Many Vpop songs have time-stamped lines (LRC).

No automatic timing (tested 2026-12-13 on 13 songs, see CLAUDE.md decisions log): the LRC times belong to one
audio release, YouTube uploads have other intros, and matching the lines to the singer's pauses or breaks was
right on only some songs — and lyrics of a DIFFERENT song scored as high, so the app could not know when it
was wrong. Instead the website lets the user tap the line being sung; LRC times then give the rest.

Several options are returned (same song name can be a different song by another artist), best first:
artist found in the video title/channel, then time-stamped, then length closest to the video.
Cached in data/songs/<id>/lyrics.json.
"""
import json
import os
import re
import unicodedata
import urllib.parse
import urllib.request

from .download import read_meta
from .paths import song_dir

API = "https://lrclib.net/api/search"
UA = "karaoke-key-finder/0.1 (personal use)"
MAX_OPTIONS = 5

_JUNK = re.compile(
    r"\b(official|music|video|mv|m v|lyrics?|lyric video|audio|visuali[sz]er|karaoke|beat|instrumental|"
    r"tone nam|tone nu|ha tone|nang tone|nhac song|live|cover|remix|version|ver|prod|by|hd|4k|"
    r"vietsub|engsub|full)\b")


def fold(s: str) -> str:
    """Lowercase, no Vietnamese accents, only letters/digits/spaces ("Đừng Hỏi Em" -> "dung hoi em")."""
    s = (s or "").replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", _JUNK.sub(" ", fold(s))).strip()


def title_parts(title: str) -> list[str]:
    """'NƠI NÀY CÓ ANH | OFFICIAL MUSIC VIDEO | SƠN TÙNG M-TP' -> ['noi nay co anh', 'son tung m tp']."""
    title = re.sub(r"\(.*?\)|\[.*?\]|【.*?】", " ", title or "")
    parts = (_clean(p) for p in re.split(r"[|｜•/_]| - | – |: ", title))
    return [p for p in parts if p]


def search(q: str, timeout: float = 12) -> list[dict]:
    url = API + "?" + urllib.parse.urlencode({"q": q})
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def parse_lrc(text: str) -> list[tuple[float, str]]:
    """'[01:02.35] words' -> [(62.35, 'words')]; several time tags on one line give several entries."""
    out = []
    for raw in (text or "").splitlines():
        tags = re.findall(r"\[(\d+):(\d+(?:\.\d+)?)\]", raw)
        words = re.sub(r"\[[^\]]*\]|<\d+:\d+(?:\.\d+)?>", "", raw).strip()
        for m, s in tags:
            out.append((int(m) * 60 + float(s), words))
    return sorted(out)


# Some uploads hide look-alike Cyrillic/Greek letters in the text ("huу", "Ϲhỉ"). Vietnamese never uses them.
_LOOKALIKE = str.maketrans("АВЕКМНОРСТХаеорсуххіјϹϲΑΒΕΗΙΚΜΝΟΡΤΧΥ", "ABEKMHOPCTXaeopcyxxijCcABEHIKMNOPTXY")


def _fix(text: str) -> str:
    return unicodedata.normalize("NFC", text.translate(_LOOKALIKE)).strip()


def to_lines(c: dict) -> list[dict]:
    """Lines to show. With LRC: {"t": seconds in the LRC's own audio, "text"}; empty lines become gaps."""
    if c.get("syncedLyrics"):
        lines = [{"t": round(t, 2), "text": _fix(x)} for t, x in parse_lrc(c["syncedLyrics"])]
        while lines and not lines[0]["text"]:
            lines.pop(0)
        return lines
    return [{"t": None, "text": _fix(x)} for x in (c.get("plainLyrics") or "").splitlines()]


def options(meta: dict) -> list[dict]:
    """Lyric options for a video, best first (see module doc)."""
    parts = title_parts(meta.get("title", ""))
    if not parts:
        return []
    have = set(_clean(meta.get("title", "") + " " + meta.get("channel", "")).split())
    queries = [" ".join(parts[:2])] + parts[:2]
    seen, out = set(), []
    for q in dict.fromkeys(queries):
        for c in search(q):
            if c.get("id") in seen or c.get("instrumental") or not (c.get("syncedLyrics") or c.get("plainLyrics")):
                continue
            seen.add(c.get("id"))
            name = set(_clean(c.get("trackName", "")).split())
            if not name or not name <= have:              # the whole song name must be in the video title
                continue
            artist = set(fold(c.get("artistName", "")).split())
            c["_artist"] = len(artist & have) / len(artist) if artist else 0.0
            out.append(c)
    dur = float(meta.get("duration") or 0)
    out.sort(key=lambda c: (-c["_artist"], not c.get("syncedLyrics"), abs(float(c.get("duration") or 0) - dur)))
    # drop exact duplicates of the same text (LRCLIB has many uploads of the same lyrics)
    uniq, texts = [], set()
    for c in out:
        key = fold(" ".join(x["text"] for x in to_lines(c)))[:400]
        if key and key not in texts:
            texts.add(key)
            uniq.append(c)
    return [{"id": c.get("id"), "track": c.get("trackName"), "artist": c.get("artistName"),
             "duration": c.get("duration"), "synced": bool(c.get("syncedLyrics")), "lines": to_lines(c)}
            for c in uniq[:MAX_OPTIONS]]


def song_lyrics(video_id: str, force: bool = False) -> dict:
    """{"found", "options": [...], "reason"?}. Cached; a network failure is not cached."""
    folder = song_dir(video_id)
    cache = folder / "lyrics.json"
    if cache.exists() and not force:
        return json.loads(cache.read_text(encoding="utf-8"))
    try:
        opts = options(read_meta(video_id) or {})
    except OSError as e:
        return {"found": False, "options": [], "reason": f"The lyrics site is not reachable ({e.__class__.__name__})."}
    out = {"found": bool(opts), "options": opts}
    if not opts:
        out["reason"] = "No lyrics found for this video title."
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / "lyrics.part.json"
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, cache)
    return out
