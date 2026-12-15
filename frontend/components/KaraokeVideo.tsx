"use client";

import { useEffect, useRef, useState } from "react";

// YouTube's own player on our page, muted: only the picture comes from YouTube, nothing is downloaded.
// How to keep it in step was learned from Karaoke Now (github.com/viciousbuilders/karaoke-now, used with permission).

type YTPlayer = {
  playVideo(): void;
  pauseVideo(): void;
  seekTo(s: number, allowSeekAhead: boolean): void;
  mute(): void;
  setPlaybackRate(r: number): void;
  getPlaybackRate(): number;
  getPlayerState(): number;
  getCurrentTime(): number;
  unloadModule?(m: string): void;
  destroy(): void;
};
type YTApi = { Player: new (el: HTMLElement, o: object) => YTPlayer };
type YTWindow = Window & { YT?: YTApi; onYouTubeIframeAPIReady?: () => void };

const API_SRC = "https://www.youtube.com/iframe_api";
const PLAYING = 1;
const PAUSED = 2;
const BUFFERING = 3;

const TICK_MS = 300;
const IN_STEP_S = 0.05; // closer than this = in step
const JUMP_S = 1.5; // further off: jump there
const STUCK_S = 0.35; // still this far off after STUCK_TICKS: the gentle way does not work, jump
const STUCK_TICKS = 8;
const JUMP_WAIT_MS = 2000; // a jump makes YouTube load again: never two in a row
const RETRY_MS = 1000;

let api: Promise<YTApi> | null = null;
function loadApi(): Promise<YTApi> {
  return (api ??= new Promise((resolve, reject) => {
    const w = window as YTWindow;
    if (w.YT?.Player) return resolve(w.YT);
    w.onYouTubeIframeAPIReady = () => resolve(w.YT as YTApi);
    const s = document.createElement("script");
    s.src = API_SRC;
    s.onerror = () => {
      api = null; // allow another try
      reject(new Error("offline"));
    };
    document.head.appendChild(s);
  }));
}

type Props = {
  id: string;
  /** Seconds to add to the music's time to get the video's time. */
  offset: number;
  heard: () => number;
  playing: boolean;
  onBlocked: () => void;
};

/** The karaoke video without its sound, kept in step with our music. */
export default function KaraokeVideo({ id, offset, heard, playing, onBlocked }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const live = useRef({ offset, heard, playing, onBlocked });
  live.current = { offset, heard, playing, onBlocked };
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let gone = false;
    let player: YTPlayer | null = null;
    let timer = 0;
    let stuck = 0;
    let jumpedAt = 0;
    let askedAt = 0;
    setReady(false);

    function tick() {
      const p = player;
      if (!p || gone) return;
      const { offset, heard, playing } = live.current;
      const now = Date.now();
      const target = heard() + offset;
      const state = p.getPlayerState();
      const off = Math.max(0, target) - p.getCurrentTime();
      const rate = (r: number) => p.getPlaybackRate() !== r && p.setPlaybackRate(r);
      const jump = () => {
        if (now - jumpedAt < JUMP_WAIT_MS) return;
        jumpedAt = now;
        stuck = 0;
        rate(1);
        p.seekTo(Math.max(0, target), true);
      };

      if (!playing || target < 0) {
        // target < 0: the music has a longer start than the video, so the video waits
        if (state === PLAYING || state === BUFFERING) p.pauseVideo();
        else if (state === PAUSED && Math.abs(off) > 0.3) jump(); // moved while paused: show that picture
        return;
      }
      if (state !== PLAYING) {
        if (state !== BUFFERING && now - askedAt > RETRY_MS) {
          askedAt = now;
          p.playVideo();
        }
        return;
      }
      const far = Math.abs(off);
      stuck = far > STUCK_S ? stuck + 1 : 0;
      if (far > JUMP_S || stuck > STUCK_TICKS) jump();
      else if (far < IN_STEP_S) rate(1);
      else rate(off > 0 ? 1.05 : 0.95); // a little faster or slower: the eye does not see it
    }

    loadApi()
      .then((yt) => {
        if (gone || !box.current) return;
        const el = document.createElement("div"); // YouTube replaces this element, so React must not own it
        box.current.appendChild(el);
        player = new yt.Player(el, {
          width: "100%",
          height: "100%",
          videoId: id,
          playerVars: {
            mute: 1, controls: 0, disablekb: 1, fs: 0, rel: 0, iv_load_policy: 3, playsinline: 1,
            origin: window.location.origin,
          },
          events: {
            onReady: () => {
              if (gone) return;
              player?.mute();
              setReady(true);
              timer = window.setInterval(tick, TICK_MS);
            },
            // YouTube's automatic captions would cover the karaoke lyrics
            onStateChange: () => player?.unloadModule?.("captions"),
            onError: () => !gone && live.current.onBlocked(),
          },
        });
      })
      .catch(() => !gone && live.current.onBlocked());

    return () => {
      gone = true;
      window.clearInterval(timer);
      player?.destroy();
      box.current?.replaceChildren();
    };
  }, [id]);

  return (
    <div className="video">
      <div ref={box} className="video-box" />
      {!ready && <p className="video-wait small muted">Loading the video…</p>}
    </div>
  );
}
