// Talks to the FastAPI backend through Next.js rewrites (/api/* -> FastAPI).

export type SearchResult = {
  video_id: string;
  title: string;
  channel: string;
  duration: number | null;
  duration_text: string;
  thumbnail: string;
  long_video: boolean;
};

export type Section = {
  start_s: number;
  end_s: number;
  score_midi: number;
  high_note: string;
  voiced_fraction: number;
  /** Top high parts that do not overlap, best first (the user may switch to one). */
  candidates?: Section[];
  chosen_by_user?: boolean;
};

export type StepInfo = { name: string; state: "running" | "done"; seconds: number | null };

/** Chart data from GET /songs/{id}/notes. Notes are MIDI numbers (60 = C4); null = silence. */
export type SongView = {
  section: Section;
  duration_s: number;
  overview: { fps: number; notes: (number | null)[] };
  part: { fps: number; start_s: number; notes: (number | null)[] };
  histogram: { midi: number; name: string; seconds: number }[];
  low_note: string | null;
  high_note: string;
  top_note: string | null;
};

/** Singer's notes around the part + the user's notes moved by the found shift (times: s from part start). */
export type Overlay = { fps: number; t0: number; part_s: number; singer: (number | null)[]; user: [number, number][] };

export type JobStatus = {
  state: "none" | "queued" | "running" | "ready" | "error";
  step: string | null;
  progress: number;
  error: string | null;
  steps?: StepInfo[];
  meta?: SearchResult & { url?: string };
  section?: Section | null;
};

export type KeyResult = {
  shift: number;
  confident: boolean;
  best_score: number | null;
  gap: number | null;
  method_b_shift: number | null;
  user_voiced_s: number;
  reasons: string[];
  messages: string[];
  room_hint: string;
  warn_large_shift: boolean;
  overlay?: Overlay;
};

/** One lyrics version. t = seconds in the lyrics' own audio release (null = no times). */
export type LyricLine = { t: number | null; text: string };
export type LyricsOption = { id: number; track: string; artist: string; duration: number | null; synced: boolean; lines: LyricLine[];
  /** Breaks with another length in this recording: from this line on, add these seconds. */
  steps?: { line: number; add: number }[];
  /** About where the lyrics start in this recording (seconds to add). Only a hint. */
  guess?: number | null;
};
export type Lyrics = { found: boolean; options: LyricsOption[]; reason?: string };

export type KaraokeJob = {
  state: JobStatus["state"];
  progress: number;
  error: string | null;
  shift: number;
  source: string;
  url: string;
  room_hint: string;
  warn_large_shift: boolean;
};

export type KaraokeSourceResult = {
  karaoke_id: string;
  offset: number;
  tuning_cents: number;
  similarity: number;
  warning: string | null;
};

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, init);
  } catch {
    throw new Error("Cannot reach the server. Is the backend running on the laptop?");
  }
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail) msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* not JSON */
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  search: (q: string) => call<{ results: SearchResult[] }>(`/search?q=${encodeURIComponent(q)}`),
  startSong: (video_id: string) => call<{ state: string }>(`/songs`, json({ video_id })),
  songStatus: (id: string) => call<JobStatus>(`/songs/${id}/status`),
  startQuick: (video_id: string) => call<{ state: string }>(`/quick`, json({ video_id })),
  quickStatus: (id: string) => call<JobStatus>(`/quick/${id}/status`),
  /** `start` busts the browser cache when the user picks another part. */
  sectionClipUrl: (id: string, start?: number) =>
    `/api/songs/${id}/section_clip${start != null ? `?v=${Math.round(start)}` : ""}`,
  choosePart: (id: string, start_s: number) => call<SongView>(`/songs/${id}/section`, json({ start_s })),
  sendRecording: (id: string, blob: Blob, filename: string) => {
    const fd = new FormData();
    fd.append("file", blob, filename);
    return call<KeyResult>(`/songs/${id}/recording`, { method: "POST", body: fd });
  },
  karaoke: (id: string, shift: number, source: string) =>
    call<KaraokeJob>(`/songs/${id}/karaoke`, json({ shift, source })),
  songNotes: (id: string) => call<SongView>(`/songs/${id}/notes`),
  lyrics: (id: string) => call<Lyrics>(`/songs/${id}/lyrics`),
  karaokeSource: (id: string, video_id: string) =>
    call<{ state: JobStatus["state"]; error: string | null; result: KaraokeSourceResult | null }>(
      `/songs/${id}/karaoke_source`,
      json({ video_id }),
    ),
};

/** Call fn every `ms` until it returns state "ready" (resolve) or "error" (throw). */
export async function pollUntilReady<T extends { state: string; error?: string | null }>(
  fn: () => Promise<T>,
  onUpdate?: (t: T) => void,
  ms = 1000,
  signal?: { cancelled: boolean },
): Promise<T> {
  for (;;) {
    if (signal?.cancelled) throw new Error("cancelled");
    const r = await fn();
    onUpdate?.(r);
    if (r.state === "ready") return r;
    if (r.state === "error") throw new Error(r.error || "Something went wrong.");
    await new Promise((res) => setTimeout(res, ms));
  }
}

export function parseVideoId(text: string): string | null {
  const t = text.trim();
  const m =
    t.match(/(?:youtube\.com|youtube-nocookie\.com)\/(?:watch\?(?:.*&)?v=|embed\/|shorts\/|live\/|v\/)([A-Za-z0-9_-]{11})/) ||
    t.match(/youtu\.be\/([A-Za-z0-9_-]{11})/);
  return m ? m[1] : null;
}

export const STEP_TEXT: Record<string, string> = {
  waiting: "Waiting for another job to finish…",
  downloading: "Downloading the song…",
  separating: "Separating the voice from the music…",
  reading_notes: "Reading the singer's notes…",
  finding_part: "Finding the hardest part…",
  shifting: "Changing the key…",
  downloading_karaoke: "Downloading and checking the karaoke track…",
  ready: "Ready",
};

/** The 4 steps of "Find my key", in order, with what each one does (shown while the song is prepared). */
export const PREPARE_STEPS: { name: string; title: string; detail: string }[] = [
  { name: "downloading", title: "Download the song", detail: "Getting the audio from YouTube." },
  { name: "separating", title: "Split voice and music", detail: "An AI model (demucs) pulls the singer's voice out of the song." },
  { name: "reading_notes", title: "Read the singer's notes", detail: "An AI model (CREPE) reads which note is sung, 100 times a second." },
  { name: "finding_part", title: "Find the hardest part", detail: "The 15 seconds with the highest notes, usually the chorus." },
];
