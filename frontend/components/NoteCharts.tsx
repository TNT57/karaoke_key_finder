"use client";

import { useEffect, useId, useRef, useState } from "react";
import type { Overlay, SongView } from "@/lib/api";

// Notes are MIDI numbers: 60 = C4, +1 = one semitone (one "step" of the karaoke Key button).
const NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
export function noteName(m: number) {
  const r = Math.round(m);
  return `${NAMES[((r % 12) + 12) % 12]}${Math.floor(r / 12) - 1}`;
}
const isNatural = (m: number) => !NAMES[((m % 12) + 12) % 12].includes("#");
const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const clamp = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v));

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.floor(e.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

/** SVG path through the notes; null (silence) lifts the pen, so the line has gaps like the singing. */
function linePath(vals: (number | null)[], x: (i: number) => number, y: (m: number) => number) {
  let d = "";
  let pen = false;
  vals.forEach((v, i) => {
    if (v == null) {
      pen = false;
      return;
    }
    d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
    pen = true;
  });
  return d;
}

function quantile(sorted: number[], q: number) {
  return sorted[clamp(Math.floor(sorted.length * q), 0, sorted.length - 1)];
}

/** Pitch rows (one per semitone) with note names on the left. */
function Rows({ lo, hi, y, x0, x1, labelX, mark, rowH }: {
  lo: number; hi: number; y: (m: number) => number; x0: number; x1: number; labelX: number; mark?: number; rowH: number;
}) {
  // Tight rows: label only C, E, G, A (never next to each other), so names do not overlap.
  const sparse = rowH < 12;
  const out = [];
  for (let m = hi; m >= lo; m--) {
    const pc = ((m % 12) + 12) % 12;
    const nat = isNatural(m);
    const strong = m === mark;
    const labelled = sparse ? [0, 4, 7, 9].includes(pc) && Math.abs(m - (mark ?? -99)) > 1 : nat;
    out.push(
      <g key={m}>
        <line x1={x0} x2={x1} y1={y(m)} y2={y(m)} stroke={nat ? "rgba(179,169,212,.16)" : "rgba(179,169,212,.06)"} />
        {(labelled || strong) && (
          <text x={labelX} y={y(m) + 3.5} textAnchor="end" className={strong ? "axis hi" : "axis"}>
            {noteName(m)}
          </text>
        )}
      </g>,
    );
  }
  return <>{out}</>;
}

/** The whole song as one note line; the part to sing is the pink box. */
export function SongOverview({ view }: { view: SongView }) {
  const [ref, w] = useWidth();
  const clip = useId().replace(/:/g, "");
  const { notes, fps } = view.overview;
  const ok = notes.filter((v): v is number => v != null).sort((a, b) => a - b);
  const lo = ok.length ? quantile(ok, 0.02) - 1 : 48;
  const hi = ok.length ? quantile(ok, 0.98) + 1 : 72;
  const H = 70, padB = 16;
  const dur = view.duration_s || notes.length / fps;
  const x = (t: number) => (t / dur) * w;
  const y = (m: number) => 3 + (1 - (clamp(m, lo, hi) - lo) / (hi - lo)) * (H - padB - 6);
  const s = view.section;
  const bx0 = x(s.start_s), bx1 = x(s.end_s);
  const mid = clamp((bx0 + bx1) / 2, 36, w - 36);
  const path = linePath(notes, (i) => x(i / fps), y);
  return (
    <div ref={ref} className="chart">
      {w > 0 && (
        <svg width={w} height={H} role="img" aria-label={`Whole song. The part to sing is ${fmt(s.start_s)} to ${fmt(s.end_s)}.`}>
          <defs>
            <clipPath id={clip}>
              <rect x={bx0} y={0} width={bx1 - bx0} height={H} />
            </clipPath>
          </defs>
          {(s.candidates ?? [])
            .filter((c) => Math.abs(c.start_s - s.start_s) >= 1)
            .map((c) => (
              <rect key={c.start_s} x={x(c.start_s)} y={0} width={Math.max(2, x(c.end_s) - x(c.start_s))} height={H - padB}
                rx={3} fill="none" stroke="var(--muted)" strokeDasharray="3 3" />
            ))}
          <rect x={bx0} y={0} width={Math.max(2, bx1 - bx0)} height={H - padB} rx={3} fill="rgba(255,95,174,.16)" stroke="var(--wipe)" />
          <path d={path} fill="none" stroke="rgba(179,169,212,.6)" strokeWidth={1.2} strokeLinejoin="round" />
          <path d={path} fill="none" stroke="var(--wipe)" strokeWidth={1.6} strokeLinejoin="round" clipPath={`url(#${clip})`} />
          {mid - 40 > 30 && <text x={0} y={H - 3} className="axis">0:00</text>}
          {mid + 40 < w - 30 && <text x={w} y={H - 3} textAnchor="end" className="axis">{fmt(dur)}</text>}
          <text x={mid} y={H - 3} textAnchor="middle" className="axis strong">
            {fmt(s.start_s)}–{fmt(s.end_s)}
          </text>
        </svg>
      )}
    </div>
  );
}

/** The 15-second part: the melody over time (left) and how long each note is sung (bars, right). */
export function PartChart({ view, playhead }: { view: SongView; playhead?: number | null }) {
  const [ref, w] = useWidth();
  const solid = view.histogram.filter((h) => h.seconds >= 0.1);
  const hist = solid.length ? solid : view.histogram;
  if (!hist.length) return null;
  const lo = Math.min(...hist.map((h) => h.midi)) - 1;
  const hi = Math.max(...hist.map((h) => h.midi)) + 1;
  const rows = hi - lo + 1;
  const rowH = rows > 22 ? 10 : 13;
  const labelW = 34, gap = 10, padT = 18, padB = 18;
  const barW = clamp(w * 0.2, 52, 96);
  const plotW = Math.max(40, w - labelW - gap - barW);
  const H = padT + rows * rowH + padB;
  const { notes, fps } = view.part;
  const len = notes.length / fps || 15;
  const x = (t: number) => labelW + (t / len) * plotW;
  const y = (m: number) => padT + (hi - clamp(m, lo, hi) + 0.5) * rowH;
  const maxSec = Math.max(...hist.map((h) => h.seconds));
  const sec = new Map(view.histogram.map((h) => [h.midi, h.seconds]));
  const high = Math.round(view.section.score_midi);
  const bx = labelW + plotW + gap;
  const bars = [];
  for (let m = hi; m >= lo; m--) {
    const s = sec.get(m) ?? 0;
    if (s <= 0) continue;
    bars.push(
      <rect key={m} x={bx} y={y(m) - rowH * 0.36} width={Math.max(1.5, (s / maxSec) * barW)} height={rowH * 0.72} rx={2}
        fill="var(--wipe)" opacity={m === high ? 1 : 0.45}>
        <title>{`${noteName(m)}: ${s.toFixed(1)} s`}</title>
      </rect>,
    );
  }
  const ticks = [0, 5, 10, 15].filter((t) => t <= len + 0.01);
  return (
    <div ref={ref} className="chart">
      {w > 0 && (
        <svg width={w} height={H} role="img"
          aria-label={`Notes of the part, from ${noteName(lo + 1)} to ${noteName(hi - 1)}. Highest note held: ${view.high_note}.`}>
          <rect x={labelW} y={y(high) - rowH / 2} width={plotW} height={rowH} fill="rgba(255,95,174,.08)" />
          <Rows lo={lo} hi={hi} y={y} x0={labelW} x1={labelW + plotW} labelX={labelW - 6} mark={high} rowH={rowH} />
          <path d={linePath(notes, (i) => x(i / fps), y)} fill="none" stroke="var(--wipe)" strokeWidth={2.2}
            strokeLinejoin="round" strokeLinecap="round" />
          {bars}
          <line x1={bx} x2={bx} y1={padT} y2={H - padB} stroke="rgba(179,169,212,.25)" />
          {ticks.map((t) => (
            <text key={t} x={x(t)} y={H - 4} textAnchor={t === 0 ? "start" : "middle"} className="axis">{t}s</text>
          ))}
          <text x={bx} y={10} className="axis">time held</text>
          <text x={labelW} y={10} className="axis">melody</text>
          {playhead != null && playhead >= 0 && playhead <= len && (
            <line x1={x(playhead)} x2={x(playhead)} y1={padT} y2={H - padB} stroke="var(--lyric)" strokeWidth={1.5} />
          )}
        </svg>
      )}
    </div>
  );
}

/** After singing: the singer's melody (pink line) and the user's notes moved by the shift (cyan dots). */
export function OverlayChart({ overlay }: { overlay: Overlay }) {
  const [ref, w] = useWidth();
  const { singer, user, fps, t0, part_s } = overlay;
  const vals = [...singer.filter((v): v is number => v != null), ...user.map((p) => p[1])].sort((a, b) => a - b);
  if (!vals.length) return null;
  const lo = Math.floor(quantile(vals, 0.01)) - 1;
  const hi = Math.ceil(quantile(vals, 0.99)) + 1;
  const rows = hi - lo + 1;
  const rowH = clamp(220 / rows, 8, 13);
  const labelW = 34, padT = 6, padB = 18;
  const H = padT + rows * rowH + padB;
  const tEnd = t0 + singer.length / fps;
  const plotW = Math.max(40, w - labelW - 4);
  const x = (t: number) => labelW + ((t - t0) / (tEnd - t0)) * plotW;
  const y = (m: number) => padT + (hi - clamp(m, lo, hi) + 0.5) * rowH;
  const ticks = [-5, 0, 5, 10, 15, 20].filter((t) => t >= t0 - 0.01 && t <= tEnd + 0.01);
  return (
    <div ref={ref} className="chart">
      {w > 0 && (
        <svg width={w} height={H} role="img" aria-label="Your notes, moved by the found key, on top of the singer's notes.">
          <rect x={x(0)} y={padT} width={x(part_s) - x(0)} height={rows * rowH} fill="rgba(255,95,174,.07)" />
          <Rows lo={lo} hi={hi} y={y} x0={labelW} x1={labelW + plotW} labelX={labelW - 6} rowH={rowH} />
          <path d={linePath(singer, (i) => x(t0 + i / fps), y)} fill="none" stroke="var(--wipe)" strokeOpacity={0.7}
            strokeWidth={3.5} strokeLinejoin="round" strokeLinecap="round" />
          {user.map(([t, m], i) => (
            <circle key={i} cx={x(t)} cy={y(m)} r={2.2} fill="var(--key)" />
          ))}
          {ticks.map((t) => (
            <text key={t} x={x(t)} y={H - 4} textAnchor="middle" className="axis">{t}s</text>
          ))}
        </svg>
      )}
    </div>
  );
}
