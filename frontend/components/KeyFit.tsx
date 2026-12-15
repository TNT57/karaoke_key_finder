"use client";

import { KeyResult } from "@/lib/api";

const KEYS = Array.from({ length: 12 }, (_, i) => i - 6);
const sign = (s: number) => (s > 0 ? `+${s}` : `${s}`);

/** Which keys keep the whole song inside the user's voice, and where the user sang. */
export default function KeyFit({ result }: { result: KeyResult }) {
  const f = result.fit;
  if (!f) return null;
  const sung = result.confident ? result.sung_shift : null;
  return (
    <div className="verify">
      <h3>Does the whole song fit your voice?</h3>
      <p className="small">
        {f.verdict === "agree" && <>Yes. At {sign(f.key)}, its lowest and its highest part are both easy for you.</>}
        {f.verdict === "move" && (
          <>
            You sang at {sign(result.sung_shift)}. There, the {f.outside === "low" ? "lowest" : "highest"} notes of this
            song are too {f.outside} for your voice. <b>{sign(f.key)} fits better.</b>
          </>
        )}
        {f.verdict === "voice_only" && (
          <>I could not read your singing clearly, so {sign(f.key)} comes from your voice check only.</>
        )}
        {f.verdict === "too_wide" && (
          <>
            This song goes both lower and higher than your easy notes, by about {Math.max(1, Math.round(f.missing))}{" "}
            step{Math.round(f.missing) > 1 ? "s" : ""}. {sign(f.key)} is the best compromise.
          </>
        )}
        {f.also != null && <> It is near the edge of your voice, so also try {sign(f.also)}, the middle.</>}
      </p>
      {f.keys.length > 0 && (
        <>
          <ul className="keys" aria-label="Keys that fit your voice">
            {KEYS.map((k) => {
              const fits = f.keys.includes(k);
              return (
                <li
                  key={k}
                  className={`k${fits ? " fits" : ""}${k === f.key ? " best" : ""}`}
                  aria-label={`${sign(k)}: ${fits ? "fits" : "does not fit"}${k === f.key ? ", your key" : ""}${k === sung ? ", you sang here" : ""}`}
                >
                  {sign(k)}
                  {k === sung && <span className="sung" aria-hidden />}
                </li>
              );
            })}
          </ul>
          <p className="legend">
            <span className="swatch fitbox" aria-hidden /> Fits your voice
            {sung != null && (
              <>
                <span className="swatch sungdot" aria-hidden /> You sang here
              </>
            )}
          </p>
        </>
      )}
    </div>
  );
}
