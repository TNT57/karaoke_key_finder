"use client";

import { useEffect, useRef, useState } from "react";
import Player from "@/components/Player";
import Recorder from "@/components/Recorder";
import SongPicker from "@/components/SongPicker";
import VoiceCheck from "@/components/VoiceCheck";
import KeyFit from "@/components/KeyFit";
import { loadVoice, Voice } from "@/lib/voice";
import {
  api,
  JobStatus,
  KaraokeSourceResult,
  KeyResult,
  pollUntilReady,
  SearchResult,
  Section,
  SongView,
  STEP_TEXT,
  PREPARE_STEPS,
} from "@/lib/api";
import { OverlayChart, PartChart, SongOverview } from "@/components/NoteCharts";

type Screen = "pick" | "choose" | "processing" | "voice" | "record" | "result" | "player" | "quick-shift" | "quick-player";

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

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
  const [notes, setNotes] = useState<SongView | null>(null);
  const [voice, setVoice] = useState<Voice | null>(null);
  // Elapsed seconds of the step that is running now (ticks on the processing screen).
  const [stepStart, setStepStart] = useState<{ step: string | null; t: number }>({ step: null, t: 0 });
  const [now, setNow] = useState(0);
  useEffect(() => {
    if (status?.step !== stepStart.step) setStepStart({ step: status?.step ?? null, t: Date.now() });
  }, [status?.step, stepStart.step]);
  useEffect(() => {
    if (screen !== "processing") return;
    const id = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(id);
  }, [screen]);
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
    setNotes(null);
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
      const st = await pollUntilReady(
        async () => {
          const s = await api.songStatus(video.video_id);
          if (s.state === "none") await api.startSong(video.video_id); // backend restarted: start again
          return s;
        },
        setStatus,
        1000,
        sig,
      );
      setSection(st.section ?? null);
      try {
        setNotes(await api.songNotes(video.video_id));
      } catch {
        setNotes(null); // charts are extra; the flow still works without them
      }
      if (st.steps?.length) await new Promise((r) => setTimeout(r, 900)); // let the last ✓ be seen
      if (sig.cancelled) return;
      const v = voice ?? loadVoice();
      setVoice(v);
      setScreen(v ? "record" : "voice");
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
      await pollUntilReady(
        async () => {
          const s = await api.quickStatus(video.video_id);
          if (s.state === "none") await api.startQuick(video.video_id); // backend restarted: start again
          return s;
        },
        setStatus,
        1500,
        sig,
      );
      setQuickReady(true);
    } catch (e) {
      if ((e as Error).message !== "cancelled") setError((e as Error).message);
    }
  }

  // ---- The highest part is sometimes an ad-lib with no words: let the user sing another part
  const [partBusy, setPartBusy] = useState(false);
  async function pickPart(start_s: number) {
    if (!video) return;
    setPartBusy(true);
    setError(null);
    try {
      setNotes(await api.choosePart(video.video_id, start_s));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setPartBusy(false);
    }
  }

  // ---- Steps 7–8
  async function sendRecording(blob: Blob, filename: string) {
    if (!video) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.sendRecording(video.video_id, blob, filename, voice);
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
        <button className="link brand" onClick={reset} aria-label="Karaoke Key Finder, start again" style={{ textDecoration: "none" }}>
          <span className="dot" aria-hidden />
          Karaoke Key Finder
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
          <h1 className="hero wipe">Sing every song in your own key.</h1>
          <p className="lead">
            Pick a song, sing its hardest part, and get the music shifted to fit your voice.
          </p>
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
          <button className="primary big choice" onClick={findMyKey}>
            Find my key
            <span className="sub">Hear the hardest part, sing it alone, get your key. About 1 minute.</span>
          </button>
          <button className="big choice" onClick={quickMode}>
            I know my shift
            <span className="sub">Change the key of this video by a number you choose. Good for karaoke videos.</span>
          </button>
          <button className="link" onClick={() => setScreen("pick")}>
            Pick another video
          </button>
        </div>
      )}

      {screen === "processing" && !error && (
        <div className="card" role="status" aria-live="polite">
          <h3>Getting the song ready</h3>
          {(!status || status.state === "queued" || status.step === "waiting") && (
            <p className="muted small">{STEP_TEXT.waiting}</p>
          )}
          <ol className="psteps">
            {PREPARE_STEPS.map((p, i) => {
              const s = status?.steps?.find((x) => x.name === p.name);
              const state = status?.state === "ready" ? "done" : s?.state ?? "todo";
              const secs = s?.seconds;
              const time =
                state === "done"
                  ? secs == null
                    ? ""
                    : secs < 0.5
                      ? "already saved"
                      : `${Math.round(secs)} s`
                  : state === "running"
                    ? `${Math.max(0, Math.floor((now - stepStart.t) / 1000))} s`
                    : "";
              return (
                <li key={p.name} className={`pstep ${state}`}>
                  <span className="pmark" aria-hidden>
                    {state === "done" ? "✓" : i + 1}
                  </span>
                  <div className="pbody">
                    <div className={state === "running" ? "ptitle wipe singing" : "ptitle"}>{p.title}</div>
                    <div className="pdetail">{p.detail}</div>
                  </div>
                  <span className="ptime">{time}</span>
                </li>
              );
            })}
          </ol>
          <div className="meter" aria-hidden>
            <div style={{ width: `${Math.round((status?.progress ?? 0) * 100)}%` }} />
          </div>
          <p className="muted small" style={{ marginTop: 10 }}>
            About 1 minute the first time. Next time this song is instant.
          </p>
        </div>
      )}

      {/* Once per phone: lowest and highest comfortable note */}
      {screen === "voice" && (
        <VoiceCheck
          onDone={(v) => {
            setVoice(v);
            setScreen("record");
          }}
          onSkip={() => setScreen("record")}
        />
      )}

      {/* Screen 2: listen + record */}
      {screen === "record" && (
        <p className="small muted voice-line">
          {voice ? <>Your voice: <b>{voice.low_note}–{voice.high_note}</b>. </> : "No voice check yet. "}
          <button className="link inline" onClick={() => setScreen("voice")} disabled={busy}>
            {voice ? "Not you? Check again" : "Do it now (20 seconds)"}
          </button>
        </p>
      )}
      {screen === "record" && video && (
        <Recorder
          key={notes?.section.start_s ?? "clip"}
          clipUrl={api.sectionClipUrl(video.video_id, notes?.section.start_s)}
          highNote={section?.high_note}
          busy={busy}
          onUse={sendRecording}
          chart={
            notes
              ? (ph) => (
                  <>
                    <SongOverview view={notes} />
                    <p className="chart-cap">
                      The whole song, from {notes.range.low_note} to {notes.range.high_note}. The pink box is the part you
                      will sing{Math.abs(notes.section.start_s - notes.range.high_part.start_s) < 1 ? ": the highest one" : ""}.
                      {notes.range.lift &&
                        ` This song goes up ${notes.range.lift.steps} step${notes.range.lift.steps > 1 ? "s" : ""} near the end (about ${mmss(notes.range.lift.at_s)}). The app counts that.`}
                    </p>
                    {(notes.section.candidates?.length ?? 0) > 1 && (
                      <div className="parts">
                        <p className="chart-cap">
                          Does this part have no words (only &quot;aaa&quot; or &quot;hú&quot;)? Sing another high part:
                        </p>
                        <div className="part-btns" role="group" aria-label="Choose the part to sing">
                          {notes.section.candidates!.map((c, i) => {
                            const on = Math.abs(c.start_s - notes.section.start_s) < 1;
                            return (
                              <button
                                key={c.start_s}
                                className={on ? "part on" : "part"}
                                aria-pressed={on}
                                disabled={partBusy || busy || on}
                                onClick={() => pickPart(c.start_s)}
                              >
                                {mmss(c.start_s)}–{mmss(c.end_s)} <span>{i === 0 ? "highest, " : ""}up to {c.high_note}</span>
                              </button>
                            );
                          })}
                        </div>
                        {partBusy && <p className="chart-cap">Cutting the new part…</p>}
                      </div>
                    )}
                    <PartChart view={notes} playhead={ph} />
                    <p className="chart-cap">
                      The pink line is the melody. The bars show how long each note is held. Highest note held:{" "}
                      <b>{notes.high_note}</b>
                      {notes.top_note && notes.top_note !== notes.high_note ? `, with short notes up to ${notes.top_note}` : ""}.
                      {notes.low_note ? ` Lowest: ${notes.low_note}.` : ""}
                    </p>
                  </>
                )
              : undefined
          }
        />
      )}

      {/* Screen 3: result */}
      {screen === "result" && result && (
        <div className="card center">
          <div className="keyscreen solo">
            <div className="keyvalue">
              <div className="keylabel">Your key</div>
              <div className="keynum huge">{sign(result.shift)}</div>
            </div>
          </div>
          {result.confident ? (
            <p className="good" style={{ marginTop: 12 }}>I heard your key clearly.</p>
          ) : (
            <div className="warn" style={{ marginTop: 12 }}>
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
          {result.confident && result.between && Math.abs(result.between[0] - result.between[1]) === 1 && result.fit?.verdict !== "move" && (
            <p className="small">
              You sang between {sign(Math.min(...result.between))} and {sign(Math.max(...result.between))}. Both are right: try the two.
            </p>
          )}
          <KeyFit result={result} />
          {result.overlay && result.overlay.user.length > 0 && (
            <div className="verify">
              <h3>Check it yourself</h3>
              <OverlayChart overlay={result.overlay} />
              <p className="legend">
                <span className="swatch line" aria-hidden /> The singer
                <span className="swatch dot" aria-hidden /> You,{" "}
                {result.sung_shift === 0
                  ? "as you sang"
                  : `moved ${Math.abs(result.sung_shift)} step${Math.abs(result.sung_shift) > 1 ? "s" : ""} ${result.sung_shift < 0 ? "up" : "down"}`}
              </p>
              <p className="chart-cap">
                {result.sung_at &&
                  `You sang the part at about ${mmss(result.sung_at.start_s)}, not the one you heard. That is fine. `}
                {result.sung_shift === 0
                  ? "Your notes are drawn on the singer's melody."
                  : `Your notes are moved into the singer's key, then drawn on the singer's melody.`}{" "}
                If the blue dots sit on the pink line, the key is right. Octaves do not matter.
              </p>
            </div>
          )}
          <p className="small room-hint">{result.room_hint}</p>
          <p className="muted small">(Only true if the room&apos;s version is in the original singer&apos;s key.)</p>
          <div style={{ height: 14 }} />
          {result.warn_large_shift && <p className="hint">A shift of more than 4 may sound less natural.</p>}
          <div className="stack">
            {result.confident ? (
              <>
                <button
                  className="primary big"
                  onClick={() => {
                    setShift(result.shift);
                    setScreen("player");
                  }}
                >
                  Play the music in my key
                </button>
                {result.sung_shift !== result.shift && (
                  <button
                    onClick={() => {
                      setShift(result.sung_shift);
                      setScreen("player");
                    }}
                  >
                    Use {sign(result.sung_shift)}, the key I sang
                  </button>
                )}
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
          <Player
            videoId={video.video_id}
            source={source}
            sourceKey={source !== "music" && ks ? ks.offset + ks.tuning_cents / 100 : 0}
            picture={
              !ks ? null
              : source !== "music" ? { id: ks.karaoke_id, offset: 0 }
              : ks.video_offset != null ? { id: ks.karaoke_id, offset: ks.video_offset }
              : null
            }
            shift={shift}
            onShift={setShift}
            mode="key"
            spots={
              notes && (source === "music" || ks?.video_offset != null)
                ? {
                    high: Math.max(0, notes.range.high_part.start_s + (source === "music" ? 0 : ks!.video_offset!)),
                    low: Math.max(0, notes.range.low_part.start_s + (source === "music" ? 0 : ks!.video_offset!)),
                  }
                : null
            }
          >
            {ks && (
              <div className="card small">
                {source !== "music" ? (
                  <>
                    You hear the karaoke video&apos;s own music, moved to your key. The video is{" "}
                    {ks.offset === 0 ? "in the original key" : `${sign(ks.offset)} from the original key`}.{" "}
                    {ks.warning && <span className="warn-text">{ks.warning} </span>}
                    <button className="link" onClick={() => setSource("music")}>
                      Use the original song&apos;s music instead
                    </button>
                  </>
                ) : (
                  <>
                    You hear the original song&apos;s music, with the singer removed.{" "}
                    {ks.video_offset == null && "This karaoke video has another arrangement, so it cannot run with it. "}
                    <button className="link" onClick={() => setSource(ks.karaoke_id)}>
                      Use the karaoke video&apos;s music
                    </button>
                  </>
                )}
              </div>
            )}

            {!ksOpen ? (
              <button className={ks ? "" : "primary big"} onClick={() => setKsOpen(true)}>
                {ks ? "Pick another karaoke video" : "Sing with a karaoke video"}
              </button>
            ) : (
              <div className="card">
                <h3>Pick a karaoke video of this song</h3>
                <p className="muted small">
                  Its lyrics play on screen, and its music is moved to your key. Any key is fine: the app measures it.
                </p>
                {ksBusy ? (
                  <p className="muted small">Getting the sound of “{ksBusy}” and measuring its key… (about 1 minute)</p>
                ) : (
                  <>
                    <SongPicker
                      onPick={useKaraokeTrack}
                      initialQuery={`${cleanTitle(video.title)} karaoke`}
                      autoSearch
                    />
                    <button className="link" onClick={() => setKsOpen(false)}>
                      Cancel
                    </button>
                  </>
                )}
              </div>
            )}
          </Player>

          <button onClick={() => setScreen("record")}>Sing again</button>
        </div>
      )}

      {/* Quick mode */}
      {screen === "quick-shift" && video && (
        <div className="card center">
          <h3>How many steps?</h3>
          <p className="muted small" style={{ marginBottom: 14 }}>
            ▼ makes the song lower (easier if it is too high). ▲ makes it higher.
          </p>
          <div className="keyscreen">
            <button className="keybtn" aria-label="Key down" onClick={() => setShift((s) => Math.max(-12, s - 1))}>
              ▼
            </button>
            <div className="keyvalue">
              <div className="keylabel">Shift</div>
              <div className="keynum">{sign(shift)}</div>
            </div>
            <button className="keybtn" aria-label="Key up" onClick={() => setShift((s) => Math.min(12, s + 1))}>
              ▲
            </button>
          </div>
          <div style={{ height: 14 }} />
          <button className="primary big" disabled={!quickReady} onClick={() => setScreen("quick-player")}>
            {quickReady ? `Play it at ${sign(shift)}` : STEP_TEXT[status?.step ?? "downloading"] ?? "Downloading…"}
          </button>
        </div>
      )}

      {screen === "quick-player" && video && (
        <div className="stack">
          <Player
            videoId={video.video_id}
            source="original"
            picture={{ id: video.video_id, offset: 0 }}
            shift={shift}
            onShift={setShift}
            mode="quick"
          />
        </div>
      )}

      <footer className="muted small">Personal use only. Songs stay on this laptop.</footer>
    </main>
  );
}
