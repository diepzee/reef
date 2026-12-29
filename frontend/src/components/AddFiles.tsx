/**
 * Adding files to a space: choose them or drop them on the page, describe them
 * if you like, and send them. `useAddFiles` gives the page what opens the file
 * chooser, and the panel that follows the choice.
 *
 * Nothing is sent before the person says so: in a shared space, others see it.
 */

import { useEffect, useRef, useState, type ReactNode } from "react";

import { ApiError, apiGet, apiUpload } from "../api";
import { droppedFiles } from "../droppedFiles";
import { fileRef, formatBadgeOf, markOf, sizeOf } from "../libraryFile";
import { announceFoldersChanged, useFolders } from "../useFolders";
import type { Listing } from "../useItems";
import { useUnsavedGuard } from "../useUnsavedGuard";
import { FileMark } from "./FileMark";

/** Where files go, and what is already known about them. */
export interface Place {
  space: string;
  /** The path of a folder; without one, the files are in no folder. */
  folder?: string;
  /** Stable destination chosen in the app; links from assistants use a path. */
  folderId?: string;
  /** The path of the engram they belong to. */
  engram?: string;
  /** What is in the first file. */
  description?: string;
  tags?: string[];
}

interface Row {
  id: number;
  file: File;
  description: string;
  state: "chosen" | "sending" | "failed" | "kept";
  problem?: string;
  key?: string;
  /** How far reading the text got, as the server names it. */
  text?: string | null;
}

/** At most this many at a time; more is probably a whole disk by mistake. */
const MOST = 50;
/** How often to ask whether a file has been read, and for how long. */
const ASK_MS = 3000;
const ASK_TIMES = 100;

/** Name a place as the person sees it. */
const placeOf = ({ space, folder }: Place) => (folder ? `${space} / ${folder}` : space);

const count = (n: number) => `${n} ${n === 1 ? "file" : "files"}`;

/** Say what became of one file. */
function outcomeOf(row: Row): { text: string; tone: "" | "ok" | "bad" } {
  if (row.state === "sending") return { text: "Uploading…", tone: "" };
  if (row.problem) return { text: row.problem, tone: "bad" };
  if (row.state !== "kept") return { text: "", tone: "" };
  switch (row.text) {
    case "waiting": return { text: "Added. Reading it now…", tone: "" };
    case "read": return { text: "Ready to ask about", tone: "ok" };
    case "partly_read": return { text: "Ready to ask about, but only the first pages were read", tone: "ok" };
    case "unreadable": return { text: "Added, but the text in it could not be read", tone: "" };
    default: return { text: "Added. It can be found by its name and description", tone: "ok" };
  }
}

/** Say why sending failed, and what to do about it. */
function problemOf(failure: unknown): string {
  if (failure instanceof ApiError) {
    if (failure.status === 404) return "This space or folder is no longer available. Close this panel and choose again.";
    return failure.detail ?? "Reef could not keep this file. Try again.";
  }
  return "The upload did not arrive. Check your connection and try again.";
}

export function useAddFiles(place: Place, mayAdd: boolean): {
  /** Opens the file chooser; call it from a click. */
  choose: () => void;
  /** Whether files were chosen. */
  busy: boolean;
  /** Whether every chosen file is in Reef. */
  done: boolean;
  panel: ReactNode;
} {
  const { maxFileBytes, storage } = useFolders();
  const [rows, setRows] = useState<Row[]>([]);
  // The place the panel was opened for; walking on must not redirect the files.
  const [target, setTarget] = useState(place);
  const [notice, setNotice] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const lastId = useRef(0);

  const sending = rows.some((row) => row.state === "sending");
  const open = rows.length > 0;
  const ready = rows.filter((row) => row.state !== "kept" && row.state !== "sending" && !isTooLarge(row.file));

  function isTooLarge(file: File) {
    return maxFileBytes !== null && file.size > maxFileBytes;
  }

  const update = (id: number, change: Partial<Row>) =>
    setRows((now) => now.map((row) => (row.id === id ? { ...row, ...change } : row)));

  // Files that wait for a yes belong to the page they were chosen on.
  const at = JSON.stringify([place.space, place.folderId ?? place.folder ?? ""]);
  const pending = rows.some((row) => row.state === "sending" || row.state === "failed");
  const keepOpen = useRef(pending);
  keepOpen.current = pending;
  useEffect(() => {
    if (!keepOpen.current) setRows([]);
    setNotice(null);
  }, [at]);

  /** Put chosen files in the panel. */
  function take(files: File[]) {
    // A folder brings the system's hidden files along; nobody means those.
    const chosen = files.filter((file) => !file.name.startsWith("."));
    if (chosen.length === 0) return;
    setNotice(null);
    const kept = rows.every((row) => row.state === "kept") ? [] : rows;
    // Unfinished files of another place are still open; these must not join them.
    if (kept.length > 0 && placeOf(target) !== placeOf(place)) {
      setNotice(`Finish or close the files for ${placeOf(target)} first.`);
      return;
    }
    if (kept.length + chosen.length > MOST) {
      setNotice(`Add at most ${MOST} files at a time.`);
      return;
    }
    if (kept.length === 0) setTarget(place);
    setRows([
      ...kept,
      ...chosen.map((file, i): Row => ({
        id: ++lastId.current,
        file,
        description: rows.length === 0 && i === 0 ? (place.description ?? "") : "",
        state: "chosen",
      })),
    ]);
  }
  const latestTake = useRef(take);
  latestTake.current = take;

  useEffect(() => {
    if (open) heading.current?.focus();
  }, [open]);

  // Files may be dropped anywhere on the page.
  useEffect(() => {
    if (!mayAdd) return;
    const carriesFiles = (event: DragEvent) => event.dataTransfer?.types?.includes("Files") ?? false;
    const enter = (event: DragEvent) => {
      if (!carriesFiles(event)) return;
      event.preventDefault();
      setOver(true);
    };
    const leave = (event: DragEvent) => {
      if (!event.relatedTarget) setOver(false);
    };
    const release = (event: DragEvent) => {
      if (!carriesFiles(event) || !event.dataTransfer) return;
      event.preventDefault();
      setOver(false);
      droppedFiles(event.dataTransfer)
        .then((files) => latestTake.current(files))
        .catch(() => setNotice("Reef could not read what you dropped. Choose the files with New, then Files."));
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragover", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("drop", release);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragover", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("drop", release);
    };
  }, [mayAdd]);

  // Closing the tab cuts an upload off, and another page cannot say that one failed.
  useUnsavedGuard(sending, "Files are still being uploaded. Leave this page?");

  /** Send files one by one; a failure does not stop the next. */
  async function send(these: Row[]) {
    setRows((now) =>
      now.map((row) => (these.some((each) => each.id === row.id) ? { ...row, state: "sending", problem: undefined } : row)),
    );
    for (const row of these) {
      const form = new FormData();
      form.set("file", row.file, row.file.name);
      form.set("description", row.description.trim());
      if (target.folderId) form.set("folder_id", target.folderId);
      else if (target.folder) form.set("folder", target.folder);
      if (target.engram) form.set("engram", target.engram);
      for (const tag of target.tags ?? []) form.append("tags", tag);
      try {
        const kept = await apiUpload<{ key: string; text?: string }>(
          `/api/spaces/${encodeURIComponent(target.space)}/files`,
          form,
        );
        update(row.id, { state: "kept", key: kept.key, text: kept.text ?? null });
        announceFoldersChanged();
      } catch (failure) {
        update(row.id, { state: "failed", problem: problemOf(failure) });
      }
    }
  }

  // Ask until every file has been read, so the panel can say so.
  const waiting = rows.filter((row) => row.state === "kept" && row.text === "waiting").length;
  const space = target.space;
  useEffect(() => {
    if (!waiting) return;
    let asked = 0;
    const timer = setInterval(() => {
      if (++asked >= ASK_TIMES) clearInterval(timer);
      const query = new URLSearchParams({ space, kind: "file", sort: "newest", limit: "50", offset: "0" });
      apiGet<Listing>(`/api/items?${query}`)
        .then(({ items }) => {
          const now = new Map(items.flatMap((item) => (item.kind === "file" ? [[item.file.key, item.file.text_status] as const] : [])));
          const moved = (row: Row) =>
            row.key !== undefined && row.text === "waiting" && now.has(row.key) && now.get(row.key) !== "waiting";
          setRows((before) => {
            if (!before.some(moved)) return before;
            // The list below shows the same files, and still says they wait.
            queueMicrotask(announceFoldersChanged);
            return before.map((row) => (moved(row) ? { ...row, text: now.get(row.key!) } : row));
          });
        })
        .catch(() => {
          // The next time may work; the file itself is safe.
        });
    }, ASK_MS);
    return () => clearInterval(timer);
  }, [waiting, space]);

  const kept = rows.filter((row) => row.state === "kept").length;
  const done = open && kept === rows.length;
  const where = placeOf(target);
  const failed = rows.filter((row) => row.state === "failed").length;
  const limit = maxFileBytes === null ? "" : `${Math.floor(maxFileBytes / 100_000) / 10} MB`;

  const panel = (
    <>
      <input
        ref={input}
        type="file"
        multiple
        hidden
        aria-label="Choose files"
        onChange={(event) => {
          take(Array.from(event.target.files ?? []));
          event.target.value = "";
        }}
      />
      {over && mayAdd && (
        <div className="jumpstart-overlay" aria-hidden="true">
          <p>Drop to add to {placeOf(place)}</p>
        </div>
      )}
      {notice && (
        <div role="alert" className="notice">
          {notice}
        </div>
      )}
      {open && (
        <section className="add-files" aria-labelledby="add-files-title">
          <h2 id="add-files-title" ref={heading} tabIndex={-1}>
            {done ? `${count(kept)} added to ${where}` : `Add to ${where}`}
          </h2>
          {!done && storage && <p className="muted">{storage.owned_spaces.includes(target.space)
            ? `${new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(storage.remaining_bytes / 1_000_000_000)} GB available in your account.`
            : "This uses the space owner’s storage allowance."}</p>}
          {!done && target.space !== "personal" && (
            <p className="add-files-who">Everyone in {target.space} can see what you add here.</p>
          )}
          <ul>
            {rows.map((row) => {
              const named = { filename: row.file.name, mime: row.file.type, key: row.key ?? "" };
              const tooLarge = row.state === "chosen" && isTooLarge(row.file);
              const outcome = tooLarge
                ? { text: `Too large: Reef keeps files up to ${limit}`, tone: "bad" as const }
                : outcomeOf(row);
              return (
                <li key={row.id}>
                  <FileMark type={markOf(named)} label={formatBadgeOf(named)} picture={null} />
                  <div className="add-files-text">
                    <div className="add-files-line">
                      <span className="add-files-name" title={row.file.name}>{row.file.name}</span>
                      <span className="add-files-size">{sizeOf(row.file.size)}</span>
                    </div>
                    {(row.state === "chosen" || row.state === "failed") && !tooLarge && (
                      <label>
                        <span>What is it? <span className="add-files-optional">Optional, helps to find it</span></span>
                        <textarea
                          rows={row.description.length > 60 ? 4 : 1}
                          value={row.description}
                          onChange={(event) => update(row.id, { description: event.target.value })}
                        />
                      </label>
                    )}
                    {outcome.text && (
                      <p className={`add-files-outcome ${outcome.tone && `add-files-${outcome.tone}`}`}>{outcome.text}</p>
                    )}
                  </div>
                  {(row.state === "chosen" || row.state === "failed") && (
                    <button
                      type="button"
                      className="add-files-drop"
                      aria-label={`Leave out ${row.file.name}`}
                      title="Leave out"
                      onClick={() => setRows((now) => now.filter((each) => each.id !== row.id))}
                    >
                      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
                        <path d="m2.5 2.5 7 7M9.5 2.5l-7 7" />
                      </svg>
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
          <p role="status" className="sr-only">
            {sending || kept + failed > 0 ? `${kept} of ${count(rows.length)} added${failed ? `, ${failed} not added` : ""}` : ""}
          </p>
          <div className="add-files-buttons">
            {ready.length > 0 && (
              <button type="button" className="primary" disabled={sending} onClick={() => void send(ready)}>
                {ready.every((row) => row.state === "failed") ? "Try again" : `Add ${count(ready.length)}`}
              </button>
            )}
            {!sending && (
              <button type="button" onClick={() => input.current?.click()}>
                {done ? "Add more" : "Choose more"}
              </button>
            )}
            {!sending && (
              <button
                type="button"
                onClick={() => {
                  setRows([]);
                  setNotice(null);
                }}
              >
                {kept > 0 ? "Close" : "Cancel"}
              </button>
            )}
          </div>
        </section>
      )}
    </>
  );

  return { choose: () => input.current?.click(), busy: open, done, panel };
}
