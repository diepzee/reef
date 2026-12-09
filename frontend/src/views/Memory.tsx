/** The person's search choices, shared by every client connected to Reef. */
import { useEffect, useState } from "react";

import { apiGet, apiSend } from "../api";
import type { MemorySettings, MemorySetting } from "../types";

/** Each switch: its short line on the page, and the fuller explanation in its tooltip. */
const CONTROLS: { key: MemorySetting; title: string; detail: string; help: string; experimental?: boolean }[] = [
  {
    key: "semantic",
    title: "Search by meaning",
    detail: "Find related ideas even when they use different words.",
    help: "Reef compares the meaning of your question with your engrams, not only its words. A question about \u201cthe vehicle\u201d finds a note about \u201cthe car\u201d, and a question in Dutch can find a note in English. Off: only engrams that share words with your question are found.",
  },
  {
    key: "rerank",
    title: "Rerank results",
    detail: "Read the closest matches again to improve their order. This can take longer.",
    help: "A second model reads the best matches again, side by side with your question, and puts them in a better order. A search can then take a few seconds. It only runs on a large memory; on a small one, search already finds well without it.",
  },
  {
    key: "file_text",
    title: "Search inside files",
    detail: "Match text inside your files, as well as their names and descriptions.",
    help: "Reef reads the text inside the files you stored, page by page, and matches your question against it. Off: a file is found only by its name and description.",
  },
  {
    key: "codes_first",
    title: "Typed codes first",
    detail: "When your question holds a code, such as a ticket or customer number, show the engram that holds it first.",
    help: "A code is something you type exactly: a ticket, customer or policy number, a number plate, an e-mail address. With this on, the engram that holds it comes first, even when other engrams are closer in meaning. Years, dates, amounts and numbers of four digits or fewer do not count as codes. It works together with search by meaning.",
  },
  {
    key: "priming",
    title: "Priming",
    detail: "Give earlier results in the same assistant session a small boost when they also match your next question. Uses your search log. It does not affect brief.",
    help: "In one conversation, what your assistant found earlier counts a little for your next question. That helps a follow-up such as \u201cand what did that cost?\u201d. It only lasts for that conversation and needs your search log. On Reef\u2019s test set it has not helped yet.",
    experimental: true,
  },
  {
    key: "spreading",
    title: "Spreading",
    detail: "Give matching engrams a small boost when they are linked to other strong matches.",
    help: "An engram that matches your question and is linked to another strong match moves up a little. That helps when the answer sits in a linked note, such as a person\u2019s contact card. On Reef\u2019s test set it has not helped yet.",
    experimental: true,
  },
];

/** An info button that explains one switch on hover, on focus, or on a tap. */
function InfoTip({ id, title, text }: { id: string; title: string; text: string }) {
  const [open, setOpen] = useState(false);
  return (
    <span className="info-tip" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <button
        type="button"
        className="info-tip-button"
        aria-label={`About ${title}`}
        aria-describedby={id}
        aria-expanded={open}
        onClick={() => setOpen((shown) => !shown)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={(event) => { if (event.key === "Escape") setOpen(false); }}
      >
        ?
      </button>
      <span id={id} role="tooltip" className="info-tip-text" hidden={!open}>{text}</span>
    </span>
  );
}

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
      <div className="memory-head">
        <h1>Memory</h1>
        <p className="muted">Choose how Reef finds things for you. These settings apply to your account across connected assistants, including searches in shared spaces.</p>
      </div>
      {error && <p className="notice" role="alert">{error}</p>}
      {!settings ? (
        error ? <button type="button" onClick={() => setAttempt((n) => n + 1)}>Try again</button> : <p role="status" className="muted">Loading settings…</p>
      ) : (
        <>
          <div className="memory-controls" aria-busy={busy}>
            {CONTROLS.map(({ key, title, detail, help, experimental }) => (
              <div className="memory-control" key={key}>
                <div>
                  <label htmlFor={`memory-${key}`} className="memory-title">{title}</label>
                  <InfoTip id={`memory-${key}-help`} title={title} text={help} />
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
          <div className="memory-foot">
            <p className="muted">Exact searches keep their usual matching rules. These choices do not delete stored data or change anyone else’s settings.</p>
            <button type="button" disabled={busy} onClick={() => save(Object.fromEntries(CONTROLS.map(({ key }) => [key, null])))}>Use Reef defaults</button>
          </div>
          <p className="memory-status muted" role="status">{status}</p>
        </>
      )}
    </div>
  );
}
