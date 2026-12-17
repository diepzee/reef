/**
 * The offer to join documents that are stored in parts.
 *
 * Some documents were cut into parts before they were stored, as
 * "name.pdf (part1of4)". The worker can join a complete set into one PDF.
 * This shows the offer when there is something to join, and follows the
 * work until it is done.
 */

import { useEffect, useState } from "react";

import { apiGet, apiSend } from "../api";

interface Parts {
  sets: number;
  files: number;
  joining: number;
  failed: number;
}

/** How often to ask how far the worker is, in milliseconds. */
const POLL_MS = 5000;

export function FileParts({ onJoined }: { onJoined: () => void }) {
  const [parts, setParts] = useState<Parts | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    apiGet<Parts>("/api/files/parts")
      .then(setParts)
      .catch(() => undefined); // The offer is extra: without it the page still works.
  }, []);

  // While the worker joins, ask again; each finished document changes the list.
  useEffect(() => {
    if (!parts || !parts.joining) return;
    const timer = window.setTimeout(() => {
      apiGet<Parts>("/api/files/parts")
        .then((next) => {
          if (next.sets !== parts.sets || next.failed !== parts.failed) onJoined();
          setParts(next);
        })
        .catch(() => undefined);
    }, POLL_MS);
    return () => window.clearTimeout(timer);
  }, [parts, onJoined]);

  if (!parts) return null;
  const name = (count: number) => (count === 1 ? "1 document" : `${count} documents`);
  const unjoined = parts.failed > 0 && (
    <div className="notice">
      {name(parts.failed)} stored in parts could not be joined. A part cannot be opened, or its pages
      do not add up. The parts are kept.
    </div>
  );
  if (!parts.sets) return unjoined || null;

  if (parts.joining > 0) {
    return (
      <>
        <div className="disclosure files-parts" role="status">
          Joining {name(parts.joining)}. This list updates as each one is done.
        </div>
        {unjoined}
      </>
    );
  }
  return (
    <>
      <div className="disclosure files-parts">
        <span>
          {parts.files} files are parts of {name(parts.sets)}. reef can join each document into one
          PDF. The joined file replaces its parts.
        </span>
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            setFailed(false);
            setBusy(true);
            apiSend<Parts>("POST", "/api/files/join")
              .then(setParts)
              .catch(() => setFailed(true))
              .finally(() => setBusy(false));
          }}
        >
          Join the parts
        </button>
        {failed && <span className="files-parts-failed">Could not start. Try again.</span>}
      </div>
      {unjoined}
    </>
  );
}
