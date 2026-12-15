"""Karaoke Key Finder — command line.

Run from the backend folder:
  ..\\.venv\\Scripts\\python.exe cli.py search "Chúng ta của hiện tại"
  ..\\.venv\\Scripts\\python.exe cli.py run <video_id or link> --recording me.webm
  ..\\.venv\\Scripts\\python.exe cli.py quick <video_id or link> --shift -2
  ..\\.venv\\Scripts\\python.exe cli.py prepare <video_id or link>          (steps 2–5 only)
  ..\\.venv\\Scripts\\python.exe cli.py karaoke <video_id> --shift -3        (shifted music only)
  ..\\.venv\\Scripts\\python.exe cli.py karaoke-source <video_id> <karaoke video_id or link>
"""
import argparse
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):  # Vietnamese titles in the Windows console
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from pipeline import download, shift, song  # noqa: E402


def _video_id(text: str) -> str:
    vid = download.parse_video_id(text)
    if not vid:
        sys.exit(f"Not a YouTube link or video ID: {text!r}. Use 'cli.py search' to find the ID.")
    return vid


def _progress(step: str, frac: float) -> None:
    print(f"  [{frac * 100:3.0f}%] {step}", flush=True)


def room_hint(semitones: int) -> str:
    if semitones == 0:
        return "Key 0 -> in a karaoke room, keep the original key."
    arrow, word = ("▼", "down") if semitones < 0 else ("▲", "up")
    n = abs(semitones)
    return (f"Key {semitones:+d} -> in a karaoke room, press Key {arrow} {n} time{'s' if n > 1 else ''} ({word}). "
            "(Only true if the room's version is in the original singer's key.)")


def cmd_search(a):
    results = download.search(a.query)
    if not results:
        print("No results.")
    for i, r in enumerate(results, 1):
        print(f"{i}. {r['video_id']}  [{r['duration_text']:>7}]  {r['title']}")
        print(f"   {r['channel']}")
        if r["long_video"]:
            print("   ! Long video — may include a story part. An Audio version is faster.")


def cmd_prepare(a):
    vid = _video_id(a.video)
    t0 = time.time()
    r = song.prepare(vid, progress=_progress)
    sec = r["section"]
    print(f"\n{r['meta']['title']}  ({r['meta']['duration_text']})")
    print(f"Hardest part: {sec['start_s']:.0f}s – {sec['end_s']:.0f}s, high note {sec['high_note']}")
    print(f"Clip to sing: data/songs/{vid}/section_clip.wav   Pitch plot: data/songs/{vid}/pitch_plot.png")
    print(f"Times: {r['timings']}  total {time.time() - t0:.0f}s")
    return vid


def cmd_run(a):
    vid = cmd_prepare(a)
    rec = Path(a.recording)
    if not rec.exists():
        sys.exit(f"Recording not found: {rec}")
    r = song.analyze(vid, rec)
    print(f"\nYour key: {r['shift']:+d}  ({'confident' if r['confident'] else 'LOW confidence — please sing again'})")
    print(f"  score {r['best_score']}, gap {r['gap']}, method B {r['method_b_shift']}, singing heard {r['user_voiced_s']}s")
    for m in r["messages"]:
        print("  -", m)
    print(room_hint(r["shift"]))
    if abs(r["shift"]) > shift.WARN_ABOVE:
        print(f"  Note: a shift of more than {shift.WARN_ABOVE} may sound less natural.")
    if not a.no_shift:
        t0 = time.time()
        out = song.karaoke(vid, r["shift"])
        print(f"Karaoke track in your key: {out}  ({time.time() - t0:.0f}s)")


def cmd_karaoke(a):
    vid = _video_id(a.video)
    if not song.is_prepared(vid):
        song.prepare(vid, progress=_progress)
    t0 = time.time()
    out = song.karaoke(vid, a.shift)
    print(f"{out}  ({time.time() - t0:.0f}s)")
    print(room_hint(a.shift))


def cmd_quick(a):
    vid = _video_id(a.video)
    t0 = time.time()
    song.prepare_quick(vid, progress=_progress)
    out = song.quick(vid, a.shift)
    meta = download.read_meta(vid) or {}
    print(f"{meta.get('title', vid)} shifted {a.shift:+d}: {out}  ({time.time() - t0:.0f}s)")
    if abs(a.shift) > shift.WARN_ABOVE:
        print(f"  Note: a shift of more than {shift.WARN_ABOVE} may sound less natural.")


def cmd_karaoke_source(a):
    from pipeline import karaoke_source
    vid, kid = _video_id(a.video), _video_id(a.karaoke)
    if not song.is_prepared(vid):
        song.prepare(vid, progress=_progress)
    r = karaoke_source.measure(vid, kid)
    print(f"Karaoke track offset vs original: {r['offset']:+d} semitones "
          f"(tuning {r['tuning_cents']:+.0f} cents, similarity {r['similarity']:.2f})")
    if r["warning"]:
        print("  !", r["warning"])
    if a.shift is not None:
        out, final = karaoke_source.karaoke(vid, kid, a.shift)
        print(f"Your shift {a.shift:+d} vs original -> shift the karaoke track by {final:+.2f}: {out}")


def main(argv=None):
    p = argparse.ArgumentParser(description="Karaoke Key Finder")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="search YouTube (top 8)")
    s.add_argument("query")
    s.set_defaults(fn=cmd_search)
    s = sub.add_parser("prepare", help="download + split + read notes + find the hardest part")
    s.add_argument("video")
    s.set_defaults(fn=cmd_prepare)
    s = sub.add_parser("run", help="full flow with your recording")
    s.add_argument("video")
    s.add_argument("--recording", required=True, help="your singing (any audio format)")
    s.add_argument("--no-shift", action="store_true", help="do not make the karaoke track")
    s.set_defaults(fn=cmd_run)
    s = sub.add_parser("karaoke", help="music-only track shifted by N semitones")
    s.add_argument("video")
    s.add_argument("--shift", type=int, required=True)
    s.set_defaults(fn=cmd_karaoke)
    s = sub.add_parser("quick", help="Quick mode: shift the video's audio itself")
    s.add_argument("video")
    s.add_argument("--shift", type=int, required=True)
    s.set_defaults(fn=cmd_quick)
    s = sub.add_parser("karaoke-source", help="Step 1.8: measure (and shift) an existing karaoke track")
    s.add_argument("video", help="the original song")
    s.add_argument("karaoke", help="the karaoke video")
    s.add_argument("--shift", type=int, help="your shift vs the original")
    s.set_defaults(fn=cmd_karaoke_source)
    a = p.parse_args(argv)
    try:
        a.fn(a)
    except (RuntimeError, ValueError) as e:
        sys.exit(f"Error: {e}")


if __name__ == "__main__":
    main()
