"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { extFor, useMic } from "@/lib/useMic";
import { saveVoice, Voice } from "@/lib/voice";

type End = "low" | "high";
type Note = { midi: number; note: string };

const SECONDS = 8;
const TEXT: Record<End, { title: string; how: string }> = {
  low: {
    title: "Your low note",
    how: "Sing “aaa” and slide down. Stop at the lowest note that still sounds easy, and hold it for 2 seconds.",
  },
  high: {
    title: "Your high note",
    how: "Sing “aaa” and slide up. Stop at the highest note that still feels easy, and hold it for 2 seconds. Do not push.",
  },
};

/** Once per phone: the lowest and highest comfortable note, so the app can keep the whole song inside the voice. */
export default function VoiceCheck({ onDone, onSkip }: { onDone: (v: Voice) => void; onSkip: () => void }) {
  const [notes, setNotes] = useState<Partial<Record<End, Note>>>({});
  const [end, setEnd] = useState<End>("low");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const mic = useMic(SECONDS, async (blob) => {
    setBusy(true);
    setProblem(null);
    try {
      const r = await api.voiceNote(blob, `voice.${extFor(blob.type)}`, end);
      if (r.midi == null || r.note == null) {
        setProblem("I did not hear one steady note. Hold the last note for 2 seconds, close to the phone.");
        return;
      }
      const next = { ...notes, [end]: { midi: r.midi, note: r.note } };
      if (next.low && next.high && next.high.midi - next.low.midi < 7) {
        setProblem("Your low and high notes are too close together. Slide further, then hold.");
        return;
      }
      setNotes(next);
      if (!next.high) setEnd("high");
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  });

  const { low, high } = notes;
  const done = low && high;

  function save() {
    if (!low || !high) return;
    const v: Voice = { low: low.midi, high: high.midi, low_note: low.note, high_note: high.note };
    saveVoice(v);
    onDone(v);
  }

  return (
    <div className="card">
      <h3>First, a quick voice check</h3>
      <p className="muted small">
        Only once on this phone. With your lowest and highest easy note, the app can pick a key where the whole song
        fits your voice, not only one part.
      </p>
      <ol className="ends">
        {(["low", "high"] as End[]).map((e) => (
          <li key={e} className={e === end && !done ? "end on" : "end"}>
            <div className="end-head">
              <b>{TEXT[e].title}</b>
              {notes[e] && <span className="end-note">{notes[e].note}</span>}
              {notes[e] && !mic.recording && !busy && (
                <button className="link small" onClick={() => {
                  setNotes((n) => ({ ...n, [e]: undefined }));
                  setProblem(null);
                  setEnd(e);
                }}>
                  Again
                </button>
              )}
            </div>
            {e === end && !done && <p className="small">{TEXT[e].how}</p>}
          </li>
        ))}
      </ol>
      {!mic.ok && <p className="warn small">The microphone needs a secure page (https:// or localhost).</p>}
      {(problem || mic.error) && <p className="hint" role="alert">{problem ?? mic.error}</p>}
      <div className="stack" style={{ marginTop: 12 }}>
        {done ? (
          <button className="primary big" onClick={save}>Save my voice</button>
        ) : mic.recording ? (
          <button className="danger big" onClick={mic.stop}>
            Stop ({Math.floor(mic.seconds)} / {SECONDS} s)
          </button>
        ) : (
          <button className="primary big" onClick={mic.start} disabled={busy || !mic.ok}>
            {busy ? "Listening to your note…" : `Record my ${end} note`}
          </button>
        )}
        <button className="link" onClick={onSkip} disabled={mic.recording || busy}>
          Skip for now
        </button>
      </div>
    </div>
  );
}
