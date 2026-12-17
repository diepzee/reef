/**
 * The folders of stored files, unfolded under "Files" in the sidebar.
 *
 * It mirrors how a space unfolds into its engrams. Each row is a link to
 * the Files page showing that folder, and a place to drop files on.
 */

import { useState } from "react";
import { Link, useLocation } from "react-router-dom";

import { apiSend } from "../api";
import { announceFoldersChanged, folderHref, useFolders } from "../useFolders";

export function SidebarFolders({ onNavigate }: { onNavigate?: () => void }) {
  const location = useLocation();
  const { spaces } = useFolders(true);
  const [over, setOver] = useState<string | null>(null);

  const params = new URLSearchParams(location.search);
  const space = params.get("space") ?? "";
  const folder = params.get("folder") ?? "";
  const several = spaces.length > 1;

  /** Move dropped files; the server refuses what the person may not do. */
  function drop(event: React.DragEvent, destination: string | null) {
    event.preventDefault();
    setOver(null);
    let keys: unknown;
    try {
      keys = JSON.parse(event.dataTransfer.getData("application/reef-files"));
    } catch {
      return; // An unrelated drag carries no files.
    }
    if (!Array.isArray(keys) || !keys.every((key) => typeof key === "string")) return;
    apiSend("POST", "/api/files/move", { keys, folder_id: destination })
      .catch(() => undefined) // The page reloads either way and shows where the files are.
      .then(announceFoldersChanged);
  }

  /** The drag handlers of one drop target, or none for a viewer. */
  function target(writable: boolean, id: string, destination: string | null) {
    if (!writable) return {};
    return {
      onDragOver: (event: React.DragEvent) => {
        event.preventDefault();
        setOver(id);
      },
      onDragLeave: () => setOver((current) => (current === id ? null : current)),
      onDrop: (event: React.DragEvent) => drop(event, destination),
    };
  }

  /** The class of one row, given whether it is shown and dragged over. */
  function rowClass(active: boolean, id: string) {
    return `side-page side-folder ${active ? "active" : ""} ${over === id ? "side-folder-over" : ""}`;
  }

  return (
    <div className="side-folders" role="group" aria-label="File folders">
      {spaces.map((item) => (
        <div key={item.space}>
          {several && (
            <Link
              to={folderHref(item.space, "")}
              className={`side-page side-folder side-folder-space ${space === item.space && !folder ? "active" : ""}`}
              onClick={onNavigate}
            >
              <span className="side-folder-name">{item.space}</span>
              <span className="side-count">{item.total_files}</span>
            </Link>
          )}
          <Link
            to={folderHref(item.space, "unsorted")}
            className={rowClass(space === item.space && folder === "unsorted", `${item.space}:unsorted`)}
            onClick={onNavigate}
            {...target(item.writable, `${item.space}:unsorted`, null)}
          >
            <span className="side-folder-name">Unsorted</span>
            <span className="side-count">{item.unsorted_files}</span>
          </Link>
          {item.folders.map((entry) => (
            <Link
              key={entry.id}
              to={folderHref(item.space, entry.id)}
              title={entry.path}
              className={rowClass(folder === entry.id, entry.id)}
              style={{ paddingInlineStart: `${26 + (entry.depth - 1) * 12}px` }}
              onClick={onNavigate}
              {...target(item.writable, entry.id, entry.id)}
            >
              <span className="side-folder-name">{entry.name}</span>
              <span className="side-count">{entry.total_file_count}</span>
            </Link>
          ))}
        </div>
      ))}
    </div>
  );
}
