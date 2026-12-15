"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { api, SearchResult } from "@/lib/api";

type Props = {
  onPick: (video: SearchResult) => void;
  initialQuery?: string;
  autoSearch?: boolean;
};

/** One input ("Search YouTube or paste a link") + Search button, results as thumbnail rows. */
export default function SongPicker({ onPick, initialQuery = "", autoSearch = false }: Props) {
  const [query, setQuery] = useState(initialQuery);
  const [results, setResults] = useState<SearchResult[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const searched = useRef(false);

  async function run(q: string) {
    if (!q.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const r = await api.search(q.trim());
      setResults(r.results);
    } catch (e) {
      setError((e as Error).message);
      setResults(null);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (autoSearch && initialQuery && !searched.current) {
      searched.current = true;
      run(initialQuery);
    }
  }, [autoSearch, initialQuery]);

  function submit(e: FormEvent) {
    e.preventDefault();
    run(query);
  }

  return (
    <div>
      <form className="search" onSubmit={submit}>
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search YouTube or paste a link"
          aria-label="Search YouTube or paste a link"
          enterKeyHint="search"
        />
        <button type="submit" disabled={loading || !query.trim()}>
          {loading ? "…" : "Search"}
        </button>
      </form>

      {loading && <p className="muted small">Searching YouTube…</p>}
      {error && <p className="error">{error}</p>}
      {results && results.length === 0 && !loading && <p className="muted">No results.</p>}

      {results && results.length > 0 && (
        <ul className="results">
          {results.map((r) => (
            <li key={r.video_id}>
              <button className="row" onClick={() => onPick(r)} type="button">
                <span className="thumb">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={r.thumbnail} alt="" loading="lazy" />
                  {r.duration_text && <span className="badge">{r.duration_text}</span>}
                </span>
                <span className="info">
                  <span className="title">{r.title}</span>
                  <span className="channel">{r.channel}</span>
                  {r.long_video && (
                    <span className="hint">Long video — may include a story part. An Audio version is faster.</span>
                  )}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
