// The voice check is kept in this browser only, so each phone has its owner's voice.
export type Voice = { low: number; high: number; low_note: string; high_note: string };

const KEY = "kkf-voice";

export function loadVoice(): Voice | null {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? "null");
    return v && typeof v.low === "number" && typeof v.high === "number" ? v : null;
  } catch {
    return null; // private mode, or something else wrote there
  }
}

export function saveVoice(v: Voice) {
  try {
    localStorage.setItem(KEY, JSON.stringify(v));
  } catch {
    /* private mode: it lasts until the page is closed */
  }
}
