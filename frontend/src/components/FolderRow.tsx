/**
 * The folders at the place that is open, in a row above the list: links into
 * them, and places to drop files and artifacts on.
 *
 * It stays on one level. The picker in the title has the whole tree.
 */

import { useState } from "react";
import { Link } from "react-router-dom";

import { apiSend } from "../api";
import { announceFoldersChanged, folderHref, type FolderPage, type FolderSpace } from "../useFolders";

const FOLDER = "M1.75 4.25a1 1 0 0 1 1-1h3.1l1.4 1.5h6a1 1 0 0 1 1 1v6.5a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1v-8Z";
const UP = "M8 13V3.5M3.75 7.5 8 3.25l4.25 4.25";
/** A tray: where things wait until they are filed. */
const TRAY =
  "M1.75 9.25 3.6 3.9a1 1 0 0 1 .95-.65h6.9a1 1 0 0 1 .95.65l1.85 5.35v2.5a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1v-2.5Zm0 0h3.5l.75 1.5h4l.75-1.5h3.5";

export function FolderRow({ what, item, folder }: {
  /** The page it is on; it counts and moves only that kind. */
  what: FolderPage;
  item: FolderSpace;
  /** The folder that is open, `unsorted`, or empty. */
  folder: string;
}) {
  const [over, setOver] = useState<string | null>(null);
  if (item.folders.length === 0) return null;

  const open = item.folders.find((entry) => entry.id === folder);
  const above = item.folders.find((entry) => entry.id === open?.parent_id);
  const inside = item.folders.filter((entry) => entry.parent_id === (open?.id ?? null));

  /** Move what was dropped; the server refuses what the person may not do. */
  function drop(event: React.DragEvent, destination: string | null) {
    event.preventDefault();
    setOver(null);
    let keys: unknown;
    try {
      keys = JSON.parse(event.dataTransfer.getData(`application/reef-${what}`));
    } catch {
      return; // An unrelated drag.
    }
    if (!Array.isArray(keys) || !keys.every((key) => typeof key === "string")) return;
    apiSend("POST", `/api/${what}/move`, { [what === "files" ? "keys" : "artifacts"]: keys, folder_id: destination })
      .catch(() => undefined) // The page reloads either way and shows where everything is.
      .then(announceFoldersChanged);
  }

  const place = (id: string, name: string, icon: string, count: number, title = name, up = false) => (
    <Link
      key={id}
      to={folderHref(what, item.space, id)}
      title={title}
      className={`folder-chip ${over === id ? "folder-chip-over" : ""}`}
      aria-current={folder === id ? "page" : undefined}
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
      <span className="folder-chip-name">
        {up && <span className="sr-only">Up to </span>}
        {name}
      </span>
      <span className="side-count">{count}</span>
    </Link>
  );
  const count = (entry: (typeof item.folders)[number]) =>
    what === "files" ? entry.total_file_count : entry.total_artifact_count;

  return (
    <nav className="folder-row" aria-label={`Folders of ${item.space}`}>
      {above && place(above.id, above.name, UP, count(above), `Up to ${above.path}`, true)}
      {inside.map((entry) => place(entry.id, entry.name, FOLDER, count(entry), entry.path))}
      {place("unsorted", "Not in a folder", TRAY, what === "files" ? item.unsorted_files : item.unsorted_artifacts)}
    </nav>
  );
}
