"""Steps 1–2 — search YouTube and download a video's audio.

Search uses yt-dlp flat extraction ("ytsearch8:<text>") -> id, title, channel, duration.
Download saves data/songs/<video_id>/original.wav (44.1 kHz stereo) + meta.json.
yt-dlp needs a JavaScript runtime for YouTube (Deno is used by default).
If downloads break: update yt-dlp first (uv pip install -U "yt-dlp[default]").
"""
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import audio
from .paths import song_dir

N_RESULTS = 8
LONG_VIDEO_S = 7 * 60          # show the "long video" hint above this
MAX_VIDEO_S = 30 * 60          # refuse very long videos (compilations, livestreams)

_ID = r"([A-Za-z0-9_-]{11})"
_LINK_PATTERNS = [
    re.compile(r"(?:youtube\.com|youtube-nocookie\.com)/(?:watch\?(?:.*&)?v=|embed/|shorts/|live/|v/)" + _ID),
    re.compile(r"youtu\.be/" + _ID),
]


def parse_video_id(text: str) -> str | None:
    """Return the video ID if the text is a YouTube link (or a bare 11-char ID), else None."""
    text = (text or "").strip()
    for p in _LINK_PATTERNS:
        m = p.search(text)
        if m:
            return m.group(1)
    if re.fullmatch(_ID, text) and re.search(r"[0-9_-]", text) and re.search(r"[A-Za-z]", text):
        return text  # bare ID (must mix letters with digits/-/_ so normal words are not IDs)
    return None


def thumbnail_url(video_id: str) -> str:
    return f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"


def fmt_duration(seconds) -> str:
    if seconds is None:
        return ""
    s = int(round(float(seconds)))
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _result(entry: dict) -> dict:
    vid = entry["id"]
    dur = entry.get("duration")
    return {
        "video_id": vid,
        "title": entry.get("title") or vid,
        "channel": entry.get("channel") or entry.get("uploader") or "",
        "duration": int(dur) if dur else None,
        "duration_text": fmt_duration(dur),
        "thumbnail": thumbnail_url(vid),
        "long_video": bool(dur and dur > LONG_VIDEO_S),
    }


def _ydl(extra: dict | None = None):
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True}
    opts.update(extra or {})
    return yt_dlp.YoutubeDL(opts)


def video_info(video_id: str) -> dict:
    with _ydl() as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
    return _result(info)


def search(text: str, n: int = N_RESULTS) -> list[dict]:
    """Top YouTube results for the text. If the text is a YouTube link, return just that video."""
    text = (text or "").strip()
    if not text:
        return []
    vid = parse_video_id(text)
    if vid:
        return [video_info(vid)]
    with _ydl({"extract_flat": "in_playlist", "skip_download": True}) as ydl:
        info = ydl.extract_info(f"ytsearch{n}:{text}", download=False)
    out = []
    for e in info.get("entries") or []:
        if e and e.get("id") and len(e["id"]) == 11:   # skip channels / playlists
            out.append(_result(e))
    return out[:n]


def read_meta(video_id: str) -> dict | None:
    p = song_dir(video_id) / "meta.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def download(video_id: str) -> Path:
    """Download the audio -> data/songs/<id>/original.wav + meta.json. Cached."""
    folder = song_dir(video_id)
    wav = folder / "original.wav"
    if wav.exists() and (folder / "meta.json").exists():
        return wav
    import yt_dlp
    url = f"https://www.youtube.com/watch?v={video_id}"
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        opts = {"format": "bestaudio/best", "outtmpl": os.path.join(tmp, "source.%(ext)s"),
                "match_filter": yt_dlp.utils.match_filter_func(f"duration <= {MAX_VIDEO_S}")}
        try:
            with _ydl(opts) as ydl:
                info = ydl.extract_info(url, download=True)
        except yt_dlp.utils.DownloadError as e:
            raise RuntimeError(f"YouTube download failed ({e}). Try updating yt-dlp: "
                               'uv pip install -U "yt-dlp[default]"') from e
        files = [p for p in Path(tmp).iterdir() if p.name.startswith("source.")]
        if not files:
            dur = info.get("duration") if info else None
            if dur and dur > MAX_VIDEO_S:
                raise RuntimeError(f"Video is too long ({fmt_duration(dur)}). Max is {MAX_VIDEO_S // 60} minutes.")
            raise RuntimeError("YouTube download produced no file.")
        audio.to_wav(files[0], wav, sr=44100, channels=2)
    meta = _result(info)
    meta.update({"url": url, "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return wav
