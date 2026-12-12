"use client";

import { ReactNode, useEffect, useRef, useState } from "react";

const MAX_SECONDS = 20;
const MIME_TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];

function extFor(type: string) {
  if (type.includes("mp4") || type.includes("aac")) return "mp4";
  if (type.includes("ogg")) return "ogg";
  if (type.includes("wav")) return "wav";
  return "webm";
}

type Props = {
  clipUrl: string;
  highNote?: string;
  busy: boolean;
  onUse: (blob: Blob, filename: string) => void;
  /** Optional chart of the part; gets the clip's play position (seconds) for a moving line. */
  chart?: (playhead: number | null) => ReactNode;
};

/** Step 6: play the hard part once, then the user sings it ALONE (nothing plays while recording). */
export default function Recorder({ clipUrl, highNote, busy, onUse, chart }: Props) {
  const clipRef = useRef<HTMLAudioElement>(null);
  const [playhead, setPlayhead] = useState<number | null>(null);
  const rafRef = useRef<number | null>(null);

  function followClip() {
    const a = clipRef.current;
    if (!a) return;
    setPlayhead(a.currentTime);
    if (!a.paused && !a.ended) rafRef.current = requestAnimationFrame(followClip);
  }
  useEffect(() => () => { if (rafRef.current) cancelAnimationFrame(rafRef.current); }, []);
  const recRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const timerRef = useRef<number | null>(null);
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [blob, setBlob] = useState<Blob | null>(null);
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [listened, setListened] = useState(false);
  const [micOk, setMicOk] = useState(true);

  useEffect(() => {
    setMicOk(window.isSecureContext && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined");
    return () => cleanup();
  }, []);
  useEffect(() => () => { if (blobUrl) URL.revokeObjectURL(blobUrl); }, [blobUrl]);

  function cleanup() {
    if (timerRef.current) window.clearInterval(timerRef.current);
    timerRef.current = null;
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
  }

  async function start() {
    setError(null);
    clipRef.current?.pause(); // nothing plays while recording
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        // call filters bend a singing voice -> off
        audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
      });
      streamRef.current = stream;
      const mimeType = MIME_TYPES.find((t) => MediaRecorder.isTypeSupported?.(t));
      const rec = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
      const chunks: Blob[] = [];
      rec.ondataavailable = (e) => {
        if (e.data.size > 0) chunks.push(e.data);
      };
      rec.onstop = () => {
        cleanup();
        const b = new Blob(chunks, { type: rec.mimeType || mimeType || "audio/webm" });
        setBlob(b);
        setBlobUrl(URL.createObjectURL(b));
        setRecording(false);
      };
      recRef.current = rec;
      setBlob(null);
      setBlobUrl(null);
      setSeconds(0);
      rec.start(250);
      setRecording(true);
      const t0 = Date.now();
      timerRef.current = window.setInterval(() => {
        const s = (Date.now() - t0) / 1000;
        setSeconds(s);
        if (s >= MAX_SECONDS) stop();
      }, 200);
    } catch (e) {
      cleanup();
      const err = e as DOMException;
      setError(
        err.name === "NotAllowedError"
          ? "Microphone permission was blocked. Allow the microphone for this site and try again."
          : `Could not start the microphone: ${err.message || err.name}`,
      );
    }
  }

  function stop() {
    if (recRef.current && recRef.current.state !== "inactive") recRef.current.stop();
  }

  if (!micOk) {
    return (
      <div className="card warn">
        <p>
          <b>The microphone needs a secure page.</b> Open this app with <code>https://</code> (the phone address from
          the README), or on the laptop use <code>http://localhost:3000</code>.
        </p>
      </div>
    );
  }

  return (
    <div className="stack">
      <div className="card">
        <h3>
          <span className="step-num">1</span>Listen to this part once
        </h3>
        {!chart && (
          <p className="muted small">
            This is the hardest part of the song{highNote ? ` (highest note about ${highNote})` : ""}.
          </p>
        )}
        {chart?.(playhead)}
        <audio
          ref={clipRef}
          src={clipUrl}
          controls
          preload="auto"
          onPlay={() => {
            setListened(true);
            followClip();
          }}
          onSeeked={followClip}
          onEnded={() => setPlayhead(null)}
        />
      </div>

      <div className="card">
        <h3>
          <span className="step-num">2</span>Sing it alone
        </h3>
        <p className="small">
          No music will play. Sing this part in the key that feels <b>natural for you</b>. It does not need to
          match the singer. A quiet room works best. Up to {MAX_SECONDS} seconds.
        </p>
        <div style={{ height: 12 }} />
        {!listened && !blob && <p className="muted small">Tip: listen first, then record.</p>}

        {!recording ? (
          <button className="primary big" onClick={start} disabled={busy}>
            <span>
              <span className="rec-dot" aria-hidden />
              {blob ? "Record again" : "Record"}
            </span>
          </button>
        ) : (
          <button className="danger big" onClick={stop}>
            Stop recording ({Math.floor(seconds)} / {MAX_SECONDS} s)
          </button>
        )}
        {recording && (
          <div className="meter" aria-hidden>
            <div style={{ width: `${Math.min(100, (seconds / MAX_SECONDS) * 100)}%` }} />
          </div>
        )}
        {error && <p className="error">{error}</p>}

        {blob && blobUrl && !recording && (
          <div className="stack">
            <audio src={blobUrl} controls />
            {seconds < 4 && <p className="hint">That was short. 8–15 seconds of singing works best.</p>}
            <button
              className="primary big"
              disabled={busy}
              onClick={() => onUse(blob, `recording.${extFor(blob.type)}`)}
            >
              {busy ? "Reading your notes…" : "Find my key from this recording"}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
