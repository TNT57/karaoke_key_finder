"use client";

import { useEffect, useRef, useState } from "react";
import Player from "@/components/Player";
import Recorder from "@/components/Recorder";
import SongPicker from "@/components/SongPicker";
import {
  api,
  JobStatus,
  KaraokeSourceResult,
  KeyResult,
  pollUntilReady,
  SearchResult,
  Section,
  STEP_TEXT,
} from "@/lib/api";

type Screen = "pick" | "choose" | "processing" | "record" | "result" | "player" | "quick-shift" | "quick-player";

function cleanTitle(t: string) {
  return t
    .replace(/\(.*?\)|\[.*?\]|「.*?」/g, " ")
    .replace(/official\s*(music\s*)?video|official\s*mv|\bmv\b|lyrics?\s*video|\blyrics?\b|\baudio\b|\bm\/v\b/gi, " ")
    .replace(/[|｜]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export default function Home() {
  const [screen, setScreen] = useState<Screen>("pick");
  const [video, setVideo] = useState<SearchResult | null>(null);
  const [status, setStatus] = useState<JobStatus | null>(null);
  const [section, setSection] = useState<Section | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<KeyResult | null>(null);
  const [shift, setShift] = useState(0);
  const [source, setSource] = useState("music");
  const [ksOpen, setKsOpen] = useState(false);
  const [ks, setKs] = useState<KaraokeSourceResult | null>(null);
  const [ksBusy, setKsBusy] = useState<string | null>(null);
  const [quickReady, setQuickReady] = useState(false);
  const cancel = useRef({ cancelled: false });

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [screen]);

  function reset() {
    cancel.current.cancelled = true;
    cancel.current = { cancelled: false };
    setScreen("pick");
    setVideo(null);
    setStatus(null);
    setSection(null);
    setError(null);
    setResult(null);
    setShift(0);
    setSource("music");
    setKsOpen(false);
    setKs(null);
    setQuickReady(false);
  }

  // ---- Find my key: steps 2–5
  async function findMyKey() {
    if (!video) return;
    setError(null);
    setScreen("processing");
    const sig = cancel.current;
    try {
      await api.startSong(video.video_id);
      const st = await pollUntilReady(() => api.songStatus(video.video_id), setStatus, 1500, sig);
      setSection(st.section ?? null);
      setScreen("record");
    } catch (e) {
      if ((e as Error).message !== "cancelled") setError((e as Error).message);
    }
  }

  // ---- Quick mode: download only (starts right away while the user picks the shift)
  async function quickMode() {
    if (!video) return;
    setError(null);
    setShift(-2);
    setScreen("quick-shift");
    const sig = cancel.current;
    try {
      await api.startQuick(video.video_id);
      await pollUntilReady(() => api.quickStatus(video.video_id), setStatus, 1500, sig);
      setQuickReady(true);
    } catch (e) {
      if ((e as Error).message !== "cancelled") setError((e as Error).message);
    }
  }

  // ---- Steps 7–8
  async function sendRecording(blob: Blob, filename: string) {
    if (!video) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.sendRecording(video.video_id, blob, filename);
      setResult(r);
      setShift(r.shift);
      setScreen("result");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  // ---- Step 1.8: existing karaoke track
  async function useKaraokeTrack(k: SearchResult) {
    if (!video) return;
    setKsBusy(k.title);
    setError(null);
    try {
      const r = await pollUntilReady(() => api.karaokeSource(video.video_id, k.video_id), undefined, 1500);
      setKs(r.result);
      setSource(k.video_id);
      setKsOpen(false);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setKsBusy(null);
    }
  }

  const sign = (s: number) => (s > 0 ? `+${s}` : `${s}`);

  return (
    <main>
      <header>
        <button className="link" onClick={reset} aria-label="Start again">
          <span className="logo">🎤</span> Karaoke Key Finder
        </button>
        {screen !== "pick" && (
          <button className="link small" onClick={reset}>
            New song
          </button>
        )}
      </header>

      {video && screen !== "pick" && (
        <div className="chosen">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={video.thumbnail} alt="" />
          <div>
            <div className="title">{video.title}</div>
            <div className="channel">{video.channel}</div>
          </div>
        </div>
      )}

      {error && (
        <div className="card error-card">
          <p className="error">{error}</p>
          <button onClick={reset}>Start again</button>
        </div>
      )}

      {/* Screen 1: search */}
      {screen === "pick" && (
        <>
          <p className="lead">Find the karaoke key that fits <b>your</b> voice.</p>
          <SongPicker
            onPick={(v) => {
              setVideo(v);
              setScreen("choose");
            }}
          />
        </>
      )}

      {screen === "choose" && video && (
        <div className="stack">
          {video.long_video && (
            <p className="hint">Long video — may include a story part. An Audio version is faster.</p>
          )}
          <button className="primary big" onClick={findMyKey}>
            Find my key
            <span className="sub">Listen to the hardest part, sing it, get your key</span>
          </button>
          <button className="big" onClick={quickMode}>
            I know my shift
            <span className="sub">Just change the key of this video (good for karaoke videos)</span>
          </button>
          <button className="link" onClick={() => setScreen("pick")}>
            ← Pick another video
          </button>
        </div>
      )}

      {screen === "processing" && !error && (
        <div className="card">
          <h3>Getting the song ready…</h3>
          <div className="meter">
            <div style={{ width: `${Math.round((status?.progress ?? 0) * 100)}%` }} />
          </div>
          <p className="muted small">{STEP_TEXT[status?.step ?? "waiting"] ?? status?.step}</p>
          <p className="muted small">This takes about 1 minute the first time. Next time it is instant.</p>
        </div>
      )}

      {/* Screen 2: listen + record */}
      {screen === "record" && video && (
        <Recorder
          clipUrl={api.sectionClipUrl(video.video_id)}
          highNote={section?.high_note}
          busy={busy}
          onUse={sendRecording}
        />
      )}

      {/* Screen 3: result */}
      {screen === "result" && result && (
        <div className="card center">
          <div className="small muted">Your key</div>
          <div className="huge-number">{sign(result.shift)}</div>
          {result.confident ? (
            <p className="good">Confident result.</p>
          ) : (
            <div className="warn">
              <p>
                <b>Low confidence — please sing again.</b>
              </p>
              {result.messages.map((m) => (
                <p key={m} className="small">
                  {m}
                </p>
              ))}
            </div>
          )}
          <p className="small">{result.room_hint}</p>
          <p className="muted small">(Only true if the room&apos;s version is in the original singer&apos;s key.)</p>
          {result.warn_large_shift && <p className="hint">A shift of more than 4 may sound less natural.</p>}
          <div className="stack">
            {result.confident ? (
              <>
                <button className="primary big" onClick={() => setScreen("player")}>
                  ▶ Listen in this key
                </button>
                <button onClick={() => setScreen("record")}>Sing again</button>
              </>
            ) : (
              <>
                <button className="primary big" onClick={() => setScreen("record")}>
                  Sing again
                </button>
                <button onClick={() => setScreen("player")}>Use {sign(result.shift)} anyway</button>
              </>
            )}
          </div>
        </div>
      )}

      {/* Screen 4: player (Find my key) */}
      {screen === "player" && video && (
        <div className="stack">
          <Player videoId={video.video_id} source={source} shift={shift} onShift={setShift} mode="key" />

          {source !== "music" && ks && (
            <div className="card small">
              Using the karaoke video (it is {ks.offset === 0 ? "in the original key" : `${sign(ks.offset)} vs the original`}
              {Math.abs(ks.tuning_cents) >= 10 ? `, tuning ${ks.tuning_cents > 0 ? "+" : ""}${ks.tuning_cents} cents` : ""}
              ). {ks.warning && <span className="warn-text">{ks.warning}</span>}{" "}
              <button className="link" onClick={() => setSource("music")}>
                Use the separated music instead
              </button>
            </div>
          )}

          {!ksOpen ? (
            <button className="link" onClick={() => setKsOpen(true)}>
              Hear some of the singer&apos;s voice? Use a karaoke video from YouTube instead →
            </button>
          ) : (
            <div className="card">
              <h3>Pick a karaoke video of this song</h3>
              <p className="muted small">
                I measure its key myself (titles like &quot;Tone Nam&quot; are not trusted), then shift it to your key.
              </p>
              {ksBusy ? (
                <p className="muted small">Downloading and checking “{ksBusy}”… (about 1 minute)</p>
              ) : (
                <>
                  <SongPicker
                    onPick={useKaraokeTrack}
                    initialQuery={`${cleanTitle(video.title)} karaoke`}
                    autoSearch
                  />
                  <button
                    className="link"
                    onClick={() => {
                      setSource("music");
                      setKsOpen(false);
                    }}
                  >
                    None — use the separated music
                  </button>
                </>
              )}
            </div>
          )}

          <button onClick={() => setScreen("record")}>Sing again</button>
        </div>
      )}

      {/* Quick mode */}
      {screen === "quick-shift" && video && (
        <div className="card center">
          <h3>How many steps?</h3>
          <p className="muted small">− = lower (easier for high songs), + = higher.</p>
          <div className="keyline">
            <button className="step" onClick={() => setShift((s) => Math.max(-12, s - 1))}>
              −
            </button>
            <div className="big-number">{sign(shift)}</div>
            <button className="step" onClick={() => setShift((s) => Math.min(12, s + 1))}>
              +
            </button>
          </div>
          <button className="primary big" disabled={!quickReady} onClick={() => setScreen("quick-player")}>
            {quickReady ? "Make it" : STEP_TEXT[status?.step ?? "downloading"] ?? "Downloading…"}
          </button>
        </div>
      )}

      {screen === "quick-player" && video && (
        <Player videoId={video.video_id} source="original" shift={shift} onShift={setShift} mode="quick" />
      )}

      <footer className="muted small">Personal use only. Songs stay on this laptop.</footer>
    </main>
  );
}
