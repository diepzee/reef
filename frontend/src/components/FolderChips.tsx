/**
 * The folders at the place that is open, in a row above the list: links into
 * them, and places to drop files and artifacts on.
 */

import { useState } from "react";
import { Link } from "react-router-dom";

import { dropped, moveTo } from "../moves";
import { announceFoldersChanged, folderHref, type FolderSpace } from "../useFolders";

const FOLDER = "M1.75 4.25a1 1 0 0 1 1-1h3.1l1.4 1.5h6a1 1 0 0 1 1 1v6.5a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1v-8Z";
/** A tray: where things wait until they are filed. */
const TRAY =
  "M1.75 9.25 3.6 3.9a1 1 0 0 1 .95-.65h6.9a1 1 0 0 1 .95.65l1.85 5.35v2.5a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1v-2.5Zm0 0h3.5l.75 1.5h4l.75-1.5h3.5";

export function FolderChips({ item, folder }: {
  item: FolderSpace;
  /** The folder that is open, `unsorted`, or empty. */
  folder: string;
}) {
  const [over, setOver] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  // What is in no folder waits to be filed, so there the highest folders show too.
  const parent = folder === "unsorted" ? null : folder || null;
  const inside = item.folders.filter((entry) => entry.parent_id === parent);
  if (inside.length === 0) return null;

  function drop(event: React.DragEvent, destination: string | null) {
    event.preventDefault();
    setOver(null);
    const moving = dropped(event);
    if (!moving) return;
    setProblem(null);
    moveTo(destination, moving)
      .catch((failure: unknown) => setProblem(failure instanceof Error ? failure.message : "Could not move this."))
      // Also after a failure: one kind may have moved before the other did not.
      .then(announceFoldersChanged);
  }

  const place = (id: string, name: string, icon: string, count: number, title = name) => (
    <Link
      key={id}
      to={folderHref(item.space, id)}
      title={title}
      className={`folder-chip ${over === id ? "folder-chip-over" : ""}`}
      {...(item.writable && {
        onDragOver: (event: React.DragEvent) => {
          event.preventDefault();
          setOver(id);
        },
        onDragLeave: () => setOver((current) => (current === id ? null : current)),
        onDrop: (event: React.DragEvent) => drop(event, id === "unsorted" ? null : id),
      })}
    >
      <svg className="side-index-icon" width="13" height="13" viewBox="0 0 16 16" aria-hidden="true">
        <path d={icon} />
      </svg>
      <span className="folder-chip-name">{name}</span>{" "}
      <span className="items-count">{count}</span>
    </Link>
  );

  return (
    <>
      <nav className="folder-chips" aria-label="Folders">
        {inside.map((entry) =>
          place(entry.id, entry.name, FOLDER, entry.total_file_count + entry.total_artifact_count + (entry.total_engram_count ?? 0), entry.path),
        )}
        {folder === "" && place("unsorted", "Not in a folder", TRAY, item.unsorted_files + item.unsorted_artifacts + (item.unsorted_engrams ?? 0))}
      </nav>
      {problem && (
        <div role="alert" className="notice">
          {problem}
        </div>
      )}
    </>
  );
}
