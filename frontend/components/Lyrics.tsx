"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, LyricLine, Lyrics as LyricsData } from "@/lib/api";

type Props = {
  videoId: string;
  source: string; // the track that plays (its timeline) — a sync is saved per track
  heard: () => number; // the moment of the song heard right now
  playing: boolean;
};

/** Words of a line are "sung" over about this long (only for the wipe, the line times come from the lyrics). */
const lineEnd = (t: number, next: number | undefined, text: string) =>
  Math.min(next ?? t + 6, t + 0.55 * text.split(/\s+/).length + 0.8);

/** Same words = the same line of a repeated chorus. */
const words = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();

/**
 * The same line comes several times in a song. A tap on the wrong copy would put everything a whole verse off,
 * so when the tapped one is far from where the lyrics should be, use the copy that fits (guess = rough start offset).
 */
function rightCopy(lines: LyricLine[], tapped: LyricLine, now: number, guess: number | null): number {
  const t = tapped.t as number;
  if (guess == null || Math.abs(now - t - guess) <= 20) return t;
  const copies = lines.filter((l) => l.t != null && words(l.text) === words(tapped.text)).map((l) => l.t as number);
  const best = copies.reduce((a, b) => (Math.abs(now - b - guess) < Math.abs(now - a - guess) ? b : a), t);
  return Math.abs(now - best - guess) <= 10 ? best : t;
}

/**
 * Official lyrics under the player. The app cannot time them by itself (YouTube uploads have other intros),
 * so the user taps the line they are singing once; the lyric times then move the highlight along with the music.
 */
export default function Lyrics({ videoId, source, heard, playing }: Props) {
  const [data, setData] = useState<LyricsData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pick, setPick] = useState(0);
  const [offset, setOffset] = useState<number | null>(null);
  const [cur, setCur] = useState(-1);
  const [needPlay, setNeedPlay] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);
  const lineRefs = useRef<(HTMLElement | null)[]>([]);

  useEffect(() => {
    let gone = false;
    setData(null);
    setError(null);
    setPick(0);
    api
      .lyrics(videoId)
      .then((d) => !gone && setData(d))
      .catch((e: Error) => !gone && setError(e.message));
    return () => {
      gone = true;
    };
  }, [videoId]);

  const opt = data?.options[pick];
  const timed = !!opt?.synced;
  // the recording of this video (a separate karaoke video has its own breaks and start)
  const sameRecording = source === "music" || source === "original";
  const steps = useMemo(() => (sameRecording && opt?.steps) || [], [opt, sameRecording]);
  const guess = sameRecording ? (opt?.guess ?? null) : null;
  const lines = useMemo(
    () =>
      (opt?.lines ?? []).map((l, i) => ({
        ...l,
        t: l.t == null ? null : steps.reduce((t, s) => (i >= s.line ? t + s.add : t), l.t),
      })),
    [opt, steps],
  );
  const storeKey = opt ? `lyrics-sync:${videoId}:${source}:${opt.id}${steps.length ? ":steps" : ""}` : null;

  useEffect(() => {
    setCur(-1);
    if (!storeKey) return setOffset(null);
    const v = window.localStorage.getItem(storeKey);
    setOffset(v != null && Number.isFinite(Number(v)) ? Number(v) : null);
  }, [storeKey]);

  // follow the music: current line + the wipe across it
  useEffect(() => {
    if (!timed || offset == null) return;
    let raf = 0;
    const tick = () => {
      const now = heard() - offset;
      let i = -1;
      for (let k = 0; k < lines.length; k++) {
        if ((lines[k].t ?? Infinity) <= now + 0.1) i = k;
        else break;
      }
      setCur((p) => (p === i ? p : i));
      if (i >= 0 && lines[i].text) {
        const t0 = lines[i].t as number;
        const end = lineEnd(t0, lines[i + 1]?.t ?? undefined, lines[i].text);
        const p = Math.max(0, Math.min(1, (now - t0) / Math.max(0.3, end - t0)));
        lineRefs.current[i]?.style.setProperty("--p", `${(p * 100).toFixed(1)}%`);
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [heard, lines, timed, offset]);

  // keep the current line in view (inside the lyrics box only, the page does not jump)
  useEffect(() => {
    const box = boxRef.current;
    const el = cur >= 0 ? lineRefs.current[cur] : null;
    if (!box || !el) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    box.scrollTo({ top: el.offsetTop - box.clientHeight * 0.35, behavior: reduce ? "auto" : "smooth" });
  }, [cur]);

  const tap = useCallback(
    (line: LyricLine) => {
      if (line.t == null || !storeKey) return;
      const now = heard();
      if (!playing && now < 0.5) {
        setNeedPlay(true);
        return;
      }
      setNeedPlay(false);
      const off = now - rightCopy(lines, line, now, guess);
      setOffset(off);
      window.localStorage.setItem(storeKey, String(off));
    },
    [heard, playing, storeKey, lines, guess],
  );

  function stopFollowing() {
    if (storeKey) window.localStorage.removeItem(storeKey);
    setOffset(null);
    setCur(-1);
  }

  if (error) return <div className="card small muted">Lyrics: {error}</div>;
  if (!data) return <div className="card small muted">Looking for the lyrics…</div>;
  if (!data.found || !opt) return <div className="card small muted">{data.reason ?? "No lyrics found."}</div>;

  const following = timed && offset != null;

  return (
    <div className="card lyrics-card">
      <div className="lyrics-head">
        <h3>Lyrics</h3>
        {data.options.length > 1 ? (
          <label className="small muted lyr-pick">
            Wrong song?{" "}
            <select value={pick} onChange={(e) => setPick(Number(e.target.value))}>
              {data.options.map((o, i) => (
                <option key={o.id} value={i}>
                  {o.track} – {o.artist}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <span className="small muted">
            {opt.track} – {opt.artist}
          </span>
        )}
      </div>

      <p className="small muted" aria-live="polite">
        {!timed
          ? "These lyrics have no timing. Scroll as you sing."
          : needPlay
            ? "Play the music first, then tap the line you are singing."
            : following
              ? "Following the music. Out of step? Tap the line you are singing."
              : "Play the music, then tap the line you are singing. One tap is enough for the whole song."}
        {following && (
          <>
            {" "}
            <button className="link inline" onClick={stopFollowing}>
              Stop following
            </button>
          </>
        )}
      </p>

      <div className="lyrics" ref={boxRef}>
        {lines.map((ln, i) => {
          if (!ln.text)
            return (
              <div key={i} className="lyr-gap" aria-hidden ref={(el) => void (lineRefs.current[i] = el)}>
                ♪
              </div>
            );
          const state = !following ? "" : i === cur ? "now" : i < cur ? "past" : "";
          return timed ? (
            <button
              key={i}
              ref={(el) => void (lineRefs.current[i] = el)}
              className={`lyr-line ${state} ${state === "now" ? "wipe" : ""}`}
              onClick={() => tap(ln)}
            >
              {ln.text}
            </button>
          ) : (
            <p key={i} className="lyr-line" ref={(el) => void (lineRefs.current[i] = el)}>
              {ln.text}
            </p>
          );
        })}
      </div>
      <p className="small muted lyr-src">Lyrics from LRCLIB (shared by fans). They can have small mistakes.</p>
    </div>
  );
}
