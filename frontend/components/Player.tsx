"use client";

import { ReactNode, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useLiveTrack } from "@/lib/useLiveTrack";
import KaraokeVideo from "./KaraokeVideo";
import Lyrics from "./Lyrics";

type Props = {
  videoId: string;
  source: string; // the sound: "music" | "original" | karaoke video id
  /** Key of that sound against the original song, in semitones (karaoke videos are often in another key). */
  sourceKey?: number;
  /** YouTube video to show, muted. offset = seconds to add to the music's time. */
  picture?: { id: string; offset: number } | null;
  shift: number;
  onShift: (s: number) => void;
  mode: "key" | "quick";
  /** Where the song is hardest, in seconds of this sound. */
  spots?: { high: number; low: number } | null;
  children?: ReactNode; // shown between the player and the lyrics
};

const MAX = 12;
const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
/** Shortest way to the same note name, -6 … +6 (like final_shift in karaoke_source.py). */
const circ = (x: number) => ((((x + 6) % 12) + 12) % 12) - 6;

/** Screen 4: the music in the user's key (changed live), the karaoke video, −/+ and the comfort check. */
export default function Player({ videoId, source, sourceKey = 0, picture, shift, onShift, mode, spots, children }: Props) {
  const track = useLiveTrack(api.trackUrl(videoId, source), sourceKey ? circ(shift - sourceKey) : shift);
  const { heard, playing } = track;
  const [pos, setPos] = useState(0);
  const [happy, setHappy] = useState(false);
  const [blocked, setBlocked] = useState<string | null>(null); // the video that cannot be shown here

  useEffect(() => {
    setPos(heard());
    if (!playing) return;
    const id = window.setInterval(() => setPos(heard()), 250);
    return () => window.clearInterval(id);
  }, [heard, playing, source]);

  const set = (s: number) => {
    setHappy(false);
    onShift(Math.max(-MAX, Math.min(MAX, s)));
  };
  const playFrom = (s: number) => {
    track.seek(s);
    setPos(s);
    if (!playing) track.toggle();
  };
  const sign = (s: number) => (s > 0 ? `+${s}` : `${s}`);
  const showing = picture && blocked !== picture.id ? picture : null;

  return (
    <>
      <div className="card">
        {showing && (
          <KaraokeVideo
            id={showing.id}
            offset={showing.offset}
            heard={heard}
            playing={playing}
            onBlocked={() => setBlocked(showing.id)}
          />
        )}
        {picture && !showing && (
          <p className="hint">YouTube does not allow this video to be shown here. The music still works.</p>
        )}

        <div className="transport">
          <button className="primary playbtn" onClick={track.toggle} disabled={track.state !== "ready"} aria-label={playing ? "Pause" : "Play"}>
            {playing ? "❚❚" : "▶"}
          </button>
          <input
            type="range"
            min={0}
            max={track.duration || 1}
            step={0.5}
            value={Math.min(pos, track.duration || 1)}
            disabled={track.state !== "ready"}
            aria-label="Position in the song"
            aria-valuetext={clock(pos)}
            onChange={(e) => {
              const t = Number(e.target.value);
              track.seek(t);
              setPos(t);
            }}
          />
          <span className="small muted time">
            {track.state === "loading" ? "Loading…" : `${clock(pos)} / ${clock(track.duration)}`}
          </span>
        </div>
        {track.error && <p className="error">{track.error}</p>}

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

        {Math.abs(shift) > 4 && <p className="hint">A shift of more than 4 may sound less natural.</p>}

        {mode === "key" && (
          <>
            <p className="small room-hint">
              {shift === 0
                ? "Key 0 → in a karaoke room, keep the original key."
                : `Key ${sign(shift)} → in a karaoke room, press Key ${shift < 0 ? "▼" : "▲"} ${Math.abs(shift)} time${Math.abs(shift) > 1 ? "s" : ""}.`}
              <br />
              <span className="muted">(Only true if the room&apos;s version is in the original singer&apos;s key.)</span>
            </p>
            <div className="comfort">
              {spots && (
                <>
                  <div className="small muted">Try the two hardest places first</div>
                  <div className="row2">
                    <button onClick={() => playFrom(spots.high)} disabled={track.state !== "ready"}>
                      Highest part <span className="muted small">{clock(spots.high)}</span>
                    </button>
                    <button onClick={() => playFrom(spots.low)} disabled={track.state !== "ready"}>
                      Lowest part <span className="muted small">{clock(spots.low)}</span>
                    </button>
                  </div>
                </>
              )}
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
      {children}
      {/* a karaoke video has its own lyrics; in Quick mode the video may be any video */}
      {(!showing || mode === "quick") && <Lyrics videoId={videoId} source={source} heard={heard} playing={playing} />}
    </>
  );
}
