"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, KaraokeJob, pollUntilReady } from "@/lib/api";
import Lyrics from "./Lyrics";

type Props = {
  videoId: string;
  source: string;           // "music" | "original" | karaoke video id
  shift: number;
  onShift: (s: number) => void;
  mode: "key" | "quick";
};

const MAX = 12;

/** Screen 4: audio player with the track in the user's key, −/+ and the comfort check. */
export default function Player({ videoId, source, shift, onShift, mode }: Props) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [audioEl, setAudioEl] = useState<HTMLAudioElement | null>(null);
  const setAudio = useCallback((el: HTMLAudioElement | null) => {
    audioRef.current = el;
    setAudioEl(el);
  }, []);
  const resumeAt = useRef<{ time: number; play: boolean } | null>(null);
  const reqId = useRef(0);
  const [job, setJob] = useState<KaraokeJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [readyUrl, setReadyUrl] = useState<string | null>(null);
  const [happy, setHappy] = useState(false);

  useEffect(() => {
    const id = ++reqId.current;
    const signal = { cancelled: false };
    setError(null);
    setJob(null);
    setHappy(false);
    pollUntilReady(
      () => api.karaoke(videoId, shift, source),
      (j) => {
        if (id === reqId.current) setJob(j);
      },
      1000,
      signal,
    )
      .then((j) => {
        if (id !== reqId.current) return;
        const a = audioRef.current;
        if (a && a.currentSrc) resumeAt.current = { time: a.currentTime, play: !a.paused };
        setReadyUrl(j.url);
      })
      .catch((e: Error) => {
        if (id === reqId.current && e.message !== "cancelled") setError(e.message);
      });
    return () => {
      signal.cancelled = true;
    };
  }, [videoId, shift, source]);

  function onLoaded() {
    const a = audioRef.current;
    const r = resumeAt.current;
    if (a && r) {
      a.currentTime = Math.min(r.time, Math.max(0, (a.duration || r.time) - 0.1));
      if (r.play) a.play().catch(() => {});
    }
    resumeAt.current = null;
  }

  const working = !error && (!readyUrl || !job || job.state !== "ready");
  const set = (s: number) => onShift(Math.max(-MAX, Math.min(MAX, s)));
  const sign = (s: number) => (s > 0 ? `+${s}` : `${s}`);

  return (
    <>
    <div className="card">
      <div className="keyscreen">
        <button className="keybtn" onClick={() => set(shift - 1)} disabled={shift <= -MAX} aria-label="Key down">
          ▼
        </button>
        <div className="keyvalue" aria-live="polite">
          <div className="keylabel">{mode === "quick" ? "Shift from this video" : "Your key"}</div>
          <div className="keynum">{sign(shift)}</div>
        </div>
        <button className="keybtn" onClick={() => set(shift + 1)} disabled={shift >= MAX} aria-label="Key up">
          ▲
        </button>
      </div>

      {working && (
        <p className="muted small center" style={{ marginTop: 12 }}>
          Changing the key… about 30–60 seconds the first time. After that, one step up or down is ready fast.
        </p>
      )}
      {error && <p className="error">{error}</p>}
      {readyUrl && <audio ref={setAudio} src={readyUrl} controls preload="auto" onLoadedMetadata={onLoaded} />}

      {Math.abs(shift) > 4 && <p className="hint">A shift of more than 4 may sound less natural.</p>}

      {mode === "key" && (
        <>
          <p className="small">
            {shift === 0
              ? "Key 0 → in a karaoke room, keep the original key."
              : `Key ${sign(shift)} → in a karaoke room, press Key ${shift < 0 ? "▼" : "▲"} ${Math.abs(shift)} time${Math.abs(shift) > 1 ? "s" : ""}.`}
            <br />
            <span className="muted">(Only true if the room&apos;s version is in the original singer&apos;s key.)</span>
          </p>
          <div className="comfort">
            <div className="small muted">Sing along. How does it feel?</div>
            <div className="row3">
              <button onClick={() => set(shift - 1)}>Too high</button>
              <button className="ok" onClick={() => setHappy(true)}>Just right</button>
              <button onClick={() => set(shift + 1)}>Too low</button>
            </div>
            {happy && <p className="good center">🎤 Great — your key is {sign(shift)}. Enjoy!</p>}
          </div>
        </>
      )}
    </div>
    <Lyrics videoId={videoId} source={source} audio={audioEl} />
    </>
  );
}
