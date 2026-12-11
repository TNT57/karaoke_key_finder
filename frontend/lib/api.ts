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

export type Section = { start_s: number; end_s: number; score_midi: number; high_note: string; voiced_fraction: number };

export type JobStatus = {
  state: "none" | "queued" | "running" | "ready" | "error";
  step: string | null;
  progress: number;
  error: string | null;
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
};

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
  sectionClipUrl: (id: string) => `/api/songs/${id}/section_clip`,
  sendRecording: (id: string, blob: Blob, filename: string) => {
    const fd = new FormData();
    fd.append("file", blob, filename);
    return call<KeyResult>(`/songs/${id}/recording`, { method: "POST", body: fd });
  },
  karaoke: (id: string, shift: number, source: string) =>
    call<KaraokeJob>(`/songs/${id}/karaoke`, json({ shift, source })),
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
