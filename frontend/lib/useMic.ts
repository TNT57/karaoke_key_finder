"use client";

import { useCallback, useEffect, useRef, useState } from "react";

const MIME_TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];

export function extFor(type: string) {
  if (type.includes("mp4") || type.includes("aac")) return "mp4";
  if (type.includes("ogg")) return "ogg";
  if (type.includes("wav")) return "wav";
  return "webm";
}

/** Records the microphone, for at most maxSeconds. onDone gets each finished recording. */
export function useMic(maxSeconds: number, onDone?: (blob: Blob) => void) {
  const recRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const timerRef = useRef<number | null>(null);
  const done = useRef(onDone);
  useEffect(() => { done.current = onDone; });
  const [ok, setOk] = useState(true);
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [blob, setBlob] = useState<Blob | null>(null);
  const [error, setError] = useState<string | null>(null);

  const release = useCallback(() => {
    if (timerRef.current) window.clearInterval(timerRef.current);
    timerRef.current = null;
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
  }, []);

  useEffect(() => {
    setOk(window.isSecureContext && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined");
    return () => {
      if (recRef.current) recRef.current.onstop = null; // leaving the screen: throw the recording away
      release();
    };
  }, [release]);

  const stop = useCallback(() => {
    if (recRef.current && recRef.current.state !== "inactive") recRef.current.stop();
  }, []);

  const start = useCallback(async () => {
    setError(null);
    try {
      // the iPhone needs this to open the mic again after the player used "playback"
      const session = (navigator as Navigator & { audioSession?: { type: string } }).audioSession;
      if (session) session.type = "play-and-record";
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
        release();
        const b = new Blob(chunks, { type: rec.mimeType || mimeType || "audio/webm" });
        setBlob(b);
        setRecording(false);
        done.current?.(b);
      };
      recRef.current = rec;
      setBlob(null);
      setSeconds(0);
      rec.start(250);
      setRecording(true);
      const t0 = Date.now();
      timerRef.current = window.setInterval(() => {
        const s = (Date.now() - t0) / 1000;
        setSeconds(s);
        if (s >= maxSeconds) stop();
      }, 200);
    } catch (e) {
      release();
      const err = e as DOMException;
      setError(
        err.name === "NotAllowedError"
          ? "Microphone permission was blocked. Allow the microphone for this site and try again."
          : `Could not start the microphone: ${err.message || err.name}`,
      );
    }
  }, [maxSeconds, release, stop]);

  return { ok, recording, seconds, blob, error, start, stop };
}
