"use client";

import { useCallback, useEffect, useRef, useState } from "react";

// Served as a plain file: the library turns its own code into an audio worklet, which a bundler would break.
const LIB = "/vendor/signalsmith-stretch-1.3.2.mjs";

type StretchNode = AudioNode & {
  configure(o: { blockMs: number; intervalMs: number; splitComputation: boolean }): Promise<void>;
  schedule(o: { active: boolean; semitones: number; tonalityHz: number }): Promise<unknown>;
  latency(): Promise<number>;
};
type Graph = { audio: HTMLAudioElement; ctx: AudioContext; node: Promise<StretchNode> };

export type LiveTrack = {
  state: "loading" | "ready" | "error";
  error: string | null;
  playing: boolean;
  duration: number;
  toggle: () => void;
  seek: (s: number) => void;
  /** The moment of the song that is heard right now (the key change adds a small delay). */
  heard: () => number;
};

/**
 * Plays a track and changes its key live (Signalsmith Stretch), so a new key is heard almost at once.
 * The <audio> element keeps the time; its sound goes through the key changer.
 */
export function useLiveTrack(url: string, semitones: number): LiveTrack {
  const graph = useRef<Graph | null>(null);
  const semis = useRef(semitones);
  const lag = useRef(0);
  const [state, setState] = useState<LiveTrack["state"]>("loading");
  const [error, setError] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [duration, setDuration] = useState(0);

  useEffect(() => {
    let gone = false;
    const fail = (msg: string) => {
      if (gone) return;
      setError(msg);
      setState("error");
    };
    setState("loading");
    setError(null);
    setPlaying(false);
    setDuration(0);
    if (!window.AudioWorklet) {
      fail("This browser cannot change the key here. Open the app with https:// (or localhost).");
      return;
    }
    // iPhone: play even when the silent switch is on
    const session = (navigator as Navigator & { audioSession?: { type: string } }).audioSession;
    if (session) session.type = "playback";

    const audio = new Audio(url);
    audio.preload = "auto";
    const ctx = new AudioContext({ latencyHint: "playback" });
    const source = ctx.createMediaElementSource(audio);
    const volume = ctx.createGain();
    volume.gain.value = 0.85; // a shifted loud song can go over the limit and crackle
    volume.connect(ctx.destination);

    const node = (async () => {
      const lib = await import(/* webpackIgnore: true */ /* turbopackIgnore: true */ LIB);
      const n: StretchNode = await lib.default(ctx);
      // splitComputation spreads the work evenly, so a phone does not stutter
      await n.configure({ blockMs: 120, intervalMs: 30, splitComputation: true });
      await n.schedule({ active: true, semitones: semis.current, tonalityHz: 8000 });
      lag.current = await n.latency();
      source.connect(n).connect(volume);
      return n;
    })();
    node.catch((e: Error) => fail(`The key changer did not start: ${e.message}`));

    audio.onloadedmetadata = () => {
      if (gone) return;
      setDuration(audio.duration);
      setState((s) => (s === "error" ? s : "ready"));
    };
    audio.onplay = () => setPlaying(true);
    audio.onpause = () => setPlaying(false);
    audio.onerror = () => fail("The music could not be loaded. Is the backend running on the laptop?");
    graph.current = { audio, ctx, node };
    return () => {
      gone = true;
      audio.onplay = audio.onpause = audio.onerror = audio.onloadedmetadata = null;
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
      graph.current = null;
      ctx.close().catch(() => {});
    };
  }, [url]);

  useEffect(() => {
    semis.current = semitones;
    graph.current?.node
      .then((n) => n.schedule({ active: true, semitones: semis.current, tonalityHz: 8000 }))
      .catch(() => {});
  }, [semitones]);

  const toggle = useCallback(() => {
    const g = graph.current;
    if (!g) return;
    if (!g.audio.paused) return g.audio.pause();
    // both must start inside the tap, or the iPhone stays silent
    g.ctx.resume().catch(() => {});
    g.audio.play().catch((e: Error) => {
      if (e.name !== "AbortError") setError(`The music did not start: ${e.message}`);
    });
  }, []);

  const seek = useCallback((s: number) => {
    const a = graph.current?.audio;
    if (a) a.currentTime = Math.max(0, Math.min(s, (a.duration || s) - 0.1));
  }, []);

  const heard = useCallback(() => {
    const g = graph.current;
    return g ? Math.max(0, g.audio.currentTime - lag.current - (g.ctx.outputLatency || 0)) : 0;
  }, []);

  return { state, error, playing, duration, toggle, seek, heard };
}
