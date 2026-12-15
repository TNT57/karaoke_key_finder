"""Lyrics for the player (Nathan's request 2026-12-13): the official lyrics, so the user can sing along.

Source: LRCLIB (https://lrclib.net, free, no key). Many Vpop songs have time-stamped lines (LRC).

No automatic timing (tested 2026-12-13 on 13 songs, see CLAUDE.md decisions log): the LRC times belong to one
audio release, YouTube uploads have other intros, and matching the lines to the singer's pauses or breaks was
right on only some songs — and lyrics of a DIFFERENT song scored as high, so the app could not know when it
was wrong. Instead the website lets the user tap the line being sung; LRC times then give the rest.

Several options are returned (same song name can be a different song by another artist). The song = the text whose
artist is in the video title/channel. Of its versions, the one that fits the singer's notes best comes first
(lyrics_fit.py: all repeats present, breaks as long as in this recording), so one tap holds for the whole song.
Cached in data/songs/<id>/lyrics.json.
"""
import json
import os
import re
import unicodedata
import urllib.parse
import urllib.request

import numpy as np

from . import lyrics_fit, pitch
from .download import read_meta
from .paths import song_dir

API = "https://lrclib.net/api/search"
UA = "karaoke-key-finder/0.1 (personal use)"
MAX_OPTIONS = 5
RULE = 2                   # how the versions are chosen; saved lyrics from an older rule are looked up again
SAME_SONG = 0.5            # share of word pairs in common (measured: same song >= 0.83, another song <= 0.06)
TIE = 0.02                 # fit scores this close are equal -> right artist, then closest length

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
    title = re.sub(r"\(.*?\)|\[.*?\]|【.*?】|\bM/V\b", " ", title or "", flags=re.I)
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


def _artist_match(artists: str, have: set[str]) -> float:
    """How much of the artist name is in the video title/channel (0..1). 'A; B' = two artists, the best one counts."""
    names = (set(fold(a).split()) for a in re.split(r"[;,&•/]| feat\.? | ft\.? | và | x ", artists or "", flags=re.I))
    return max((len(n & have) / len(n) for n in names if n), default=0.0)


def _word_pairs(c: dict) -> set:
    w = fold(" ".join(x["text"] for x in c["_lines"])).split()
    return set(zip(w, w[1:]))


def _same_song(a: dict, b: dict) -> bool:
    x, y = _word_pairs(a), _word_pairs(b)
    return bool(x and y) and len(x & y) / min(len(x), len(y)) >= SAME_SONG


def _best_first(versions: list[dict], dur: float, midi: np.ndarray | None) -> list[dict]:
    """Order the versions of ONE song: timed and complete for this recording first."""
    sung = lyrics_fit.singing(midi) if midi is not None else None
    for c in versions:
        c["_steps"], c["_guess"] = [], None
        if not c.get("syncedLyrics"):
            c["_score"] = -1.0
        elif sung is not None and sung.any():
            c["_lines"] = lyrics_fit.drop_unsung_intro(c["_lines"], sung, fold)
            c["_steps"] = lyrics_fit.find_steps(c["_lines"], midi, fold)
            c["_score"], c["_guess"] = lyrics_fit.fit(c["_lines"], sung, c["_steps"])
            if lyrics_fit.repeats_agree(c["_lines"], midi, c["_guess"], c["_steps"], fold):
                c["_score"] += 0.05
            if c["_artist"] == 1 and abs(c["_dur"] - dur) <= 1.5 and abs(c["_guess"]) <= 2:
                c["_score"] += 0.15        # same artist, same length, starts at the same second: made for this recording
        else:                              # karaoke video, no singer to compare with: the longest text has the repeats
            words = sum(len(x["text"].split()) for x in c["_lines"])
            c["_score"] = words / max(sum(len(x["text"].split()) for x in v["_lines"]) for v in versions) / 4
    best = max(c["_score"] for c in versions)
    return sorted(versions, key=lambda c: (c["_score"] < best - TIE, 0 if c["_score"] >= best - TIE else -c["_score"],
                                           -c["_artist"], abs(c["_dur"] - dur)))


def options(meta: dict, midi: np.ndarray | None = None) -> list[dict]:
    """Lyric options for a video, best first (see module doc). midi = the singer's notes, if the song was split."""
    parts = title_parts(meta.get("title", ""))
    if not parts:
        return []
    have = set(_clean(meta.get("title", "") + " " + meta.get("channel", "")).split())
    dur = float(meta.get("duration") or 0)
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
            c["_artist"] = _artist_match(c.get("artistName", ""), have)
            c["_dur"] = float(c.get("duration") or 0)
            c["_lines"] = to_lines(c)
            out.append(c)
    out.sort(key=lambda c: (-c["_artist"], not c.get("syncedLyrics"), abs(c["_dur"] - dur)))
    # LRCLIB has many uploads of the same lyrics: keep one per (whole text, line times)
    uniq, texts = [], set()
    for c in out:
        key = (fold(" ".join(x["text"] for x in c["_lines"])), tuple(x["t"] for x in c["_lines"]))
        if key[0] and key not in texts:
            texts.add(key)
            uniq.append(c)
    songs: list[list[dict]] = []
    for c in uniq:
        group = next((g for g in songs if _same_song(g[0], c)), None)
        if group is None:
            songs.append([c])
        else:
            group.append(c)
    songs = [_best_first(g, dur, midi) for g in songs]
    # this song's best two versions, then the best of each other song with this name, then the rest
    order = [c for g in songs[:1] for c in g[:2]] + [g[0] for g in songs[1:]] + [c for g in songs[:1] for c in g[2:]]
    return [{"id": c.get("id"), "track": c.get("trackName"), "artist": c.get("artistName"),
             "duration": c.get("duration"), "synced": bool(c.get("syncedLyrics")), "lines": c["_lines"],
             "steps": c["_steps"], "guess": c["_guess"]}
            for c in order[:MAX_OPTIONS]]


def song_lyrics(video_id: str, force: bool = False) -> dict:
    """{"found", "options": [...], "reason"?}. Cached; a network failure is not cached."""
    folder = song_dir(video_id)
    cache = folder / "lyrics.json"
    has_singer = (folder / "singer_pitch.npz").exists()
    old = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else None
    if old and not force and old.get("rule") == RULE and old.get("used_singer") == has_singer:
        return old
    try:
        opts = options(read_meta(video_id) or {}, pitch.singer_pitch(folder) if has_singer else None)
    except OSError as e:
        return old or {"found": False, "options": [],
                       "reason": f"The lyrics site is not reachable ({e.__class__.__name__})."}
    out = {"found": bool(opts), "options": opts, "rule": RULE, "used_singer": has_singer}
    if not opts:
        out["reason"] = "No lyrics found for this video title."
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / "lyrics.part.json"
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, cache)
    return out
