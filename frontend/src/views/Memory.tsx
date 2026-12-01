/** The person's search choices, shared by every client connected to Reef. */
import { useEffect, useState } from "react";

import { apiGet, apiSend } from "../api";
import type { MemorySettings, MemorySetting } from "../types";

const CONTROLS: { key: MemorySetting; title: string; detail: string; experimental?: boolean }[] = [
  { key: "semantic", title: "Search by meaning", detail: "Find related ideas even when they use different words." },
  { key: "rerank", title: "Rerank results", detail: "Read the closest matches again to improve their order. This can take longer." },
  { key: "file_text", title: "Search inside files", detail: "Match text inside your files, as well as their names and descriptions." },
  { key: "priming", title: "Priming", detail: "Give earlier results in the same assistant session a small boost when they also match your next question. Uses your search log. It does not affect brief.", experimental: true },
  { key: "spreading", title: "Spreading", detail: "Give matching engrams a small boost when they are linked to other strong matches.", experimental: true },
];

/** Load saved choices and persist each switch without changing other choices. */
export default function Memory() {
  const [settings, setSettings] = useState<MemorySettings | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    setError("");
    apiGet<MemorySettings>("/api/me/memory").then(
      (data) => { if (active) setSettings(data); },
      () => { if (active) setError("Your memory settings could not be loaded."); },
    );
    return () => { active = false; };
  }, [attempt]);

  /** Show a changed value only after the server confirms it was saved. */
  async function save(changes: Partial<Record<MemorySetting, boolean | null>>) {
    setBusy(true);
    setError("");
    setStatus("Saving…");
    try {
      setSettings(await apiSend<MemorySettings>("PATCH", "/api/me/memory", changes));
      setStatus("Saved. Your next search will use these settings.");
    } catch {
      setError("Your change could not be saved. Please try again.");
      setStatus("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="memory-settings">
      <h1>Memory</h1>
      <p className="muted">Choose how Reef finds things for you. These settings apply to your account across connected assistants, including searches in shared spaces.</p>
      {error && <p className="notice" role="alert">{error}</p>}
      {!settings ? (
        error ? <button type="button" onClick={() => setAttempt((n) => n + 1)}>Try again</button> : <p role="status">Loading settings…</p>
      ) : (
        <>
          <div className="memory-controls" aria-busy={busy}>
            {CONTROLS.map(({ key, title, detail, experimental }) => (
              <div className="memory-control" key={key}>
                <div>
                  <label htmlFor={`memory-${key}`} className="memory-title">{title}</label>
                  {experimental && <span className="memory-badge">Experimental</span>}
                  <p id={`memory-${key}-detail`} className="muted">{detail}
                    {key === "rerank" && <> Runs when the searched spaces contain at least {settings.rerank_min_engrams.toLocaleString()} engrams.</>}
                    {experimental && <> Its benefit is still being measured.</>}
                    {!settings.available[key] && <> Currently unavailable on this Reef server. Your choice is kept.</>}
                  </p>
                </div>
                <input
                  id={`memory-${key}`}
                  className="memory-switch"
                  type="checkbox"
                  role="switch"
                  aria-describedby={`memory-${key}-detail`}
                  checked={settings.values[key]}
                  disabled={busy || !settings.available[key]}
                  onChange={(event) => save({ [key]: event.target.checked })}
                />
              </div>
            ))}
          </div>
          <p className="muted">Exact searches keep their usual matching rules. These choices do not delete stored data or change anyone else’s settings.</p>
          <button type="button" disabled={busy} onClick={() => save({ priming: null, spreading: null, semantic: null, rerank: null, file_text: null })}>Use Reef defaults</button>
          <p className="memory-status muted" role="status">{status}</p>
        </>
      )}
    </div>
  );
}
