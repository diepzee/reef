/**
 * The spaces and their folders, unfolded under "Files" or "Artifacts" in the
 * sidebar.
 *
 * It mirrors how a space unfolds into its engrams. Each row is a link to the
 * page showing that place. A folder is also a place to drop things on. Files
 * and artifacts share their folders, but each tree counts only its own kind.
 */

import { useState } from "react";
import { Link, useLocation } from "react-router-dom";

import { apiSend } from "../api";
import { announceFoldersChanged, folderHref, useFolders, type FolderPage } from "../useFolders";

/** Where the folded-shut folders of a tree are remembered, per browser. */
const shutKey = (what: FolderPage) => `reef.${what}.foldersShut`;

/** Read the remembered folded-shut folders. */
function readShut(what: FolderPage): Set<string> {
  try {
    const stored: unknown = JSON.parse(window.localStorage.getItem(shutKey(what)) ?? "[]");
    return new Set(Array.isArray(stored) ? stored.filter((id) => typeof id === "string") : []);
  } catch {
    return new Set();
  }
}

export function SidebarFolders({ what, onNavigate }: { what: FolderPage; onNavigate?: () => void }) {
  const location = useLocation();
  const { spaces } = useFolders(true);
  const [over, setOver] = useState<string | null>(null);
  const [shut, setShut] = useState(() => readShut(what));

  /** Fold a folder shut or open, and remember it. */
  function toggle(id: string) {
    setShut((previous) => {
      const next = new Set(previous);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      window.localStorage.setItem(shutKey(what), JSON.stringify([...next]));
      return next;
    });
  }

  const params = new URLSearchParams(location.search);
  const here = location.pathname === `/${what}`;
  const space = here ? (params.get("space") ?? "") : "";
  const folder = here ? (params.get("folder") ?? "") : "";
  const several = spaces.length > 1;

  /** Move what was dropped; the server refuses what the person may not do. */
  function drop(event: React.DragEvent, destination: string | null) {
    event.preventDefault();
    setOver(null);
    let keys: unknown;
    try {
      keys = JSON.parse(event.dataTransfer.getData(`application/reef-${what}`));
    } catch {
      return; // An unrelated drag, or one of the other kind.
    }
    if (!Array.isArray(keys) || !keys.every((key) => typeof key === "string")) return;
    apiSend("POST", `/api/${what}/move`, { [what === "files" ? "keys" : "artifacts"]: keys, folder_id: destination })
      .catch(() => undefined) // The page reloads either way and shows where everything is.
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

  return (
    <div className="side-folders" role="group" aria-label={what === "files" ? "File folders" : "Artifact folders"}>
      {spaces.map((item) => (
        <div key={item.space}>
          {/* The heading above already stands for the only space there is. */}
          {several && (
            <div className={`side-folder-line ${space === item.space && !folder ? "active" : ""}`}>
              <Link
                to={folderHref(what, item.space, "")}
                className="side-folder-link side-folder-space"
                onClick={onNavigate}
              >
                <span className="side-folder-name">{item.space}</span>
                <span className="side-count">{what === "files" ? item.total_files : item.total_artifacts}</span>
              </Link>
            </div>
          )}
          {item.folders.map((entry) => {
            // Folders come parent first, so one pass knows every ancestor.
            const parents = new Map(item.folders.map((each) => [each.id, each.parent_id]));
            let above = entry.parent_id;
            while (above) {
              if (shut.has(above)) return null;
              above = parents.get(above) ?? null;
            }
            const hasChildren = item.folders.some((each) => each.parent_id === entry.id);
            const open = !shut.has(entry.id);
            return (
              <div
                key={entry.id}
                className={`side-folder-line ${folder === entry.id ? "active" : ""} ${over === entry.id ? "side-folder-over" : ""}`}
                style={{ paddingInlineStart: `${6 + (entry.depth - 1) * 12}px` }}
                {...target(item.writable, entry.id, entry.id)}
              >
                {hasChildren ? (
                  <button
                    type="button"
                    className="side-twist"
                    aria-expanded={open}
                    aria-label={`${open ? "Collapse" : "Expand"} ${entry.name}`}
                    onClick={() => toggle(entry.id)}
                  >
                    <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
                      <path d="M4.5 2.5 8 6l-3.5 3.5" />
                    </svg>
                  </button>
                ) : (
                  <span className="side-twist side-twist-blank" aria-hidden="true" />
                )}
                <Link
                  to={folderHref(what, item.space, entry.id)}
                  title={entry.path}
                  className="side-folder-link"
                  onClick={onNavigate}
                >
                  <svg className="side-index-icon" width="13" height="13" viewBox="0 0 16 16" aria-hidden="true">
                    <path d="M1.75 4.25a1 1 0 0 1 1-1h3.1l1.4 1.5h6a1 1 0 0 1 1 1v6.5a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1v-8Z" />
                  </svg>
                  <span className="side-folder-name">{entry.name}</span>
                  <span className="side-count">{what === "files" ? entry.total_file_count : entry.total_artifact_count}</span>
                </Link>
              </div>
            );
          })}
        </div>
      ))}
      {/* One line for everything outside a folder, whatever its space. */}
      {spaces.length > 0 && (
        <div
          className={`side-folder-line ${folder === "unsorted" ? "active" : ""} ${over === "unsorted" ? "side-folder-over" : ""}`}
          style={{ paddingInlineStart: "6px" }}
          {...target(spaces.some((item) => item.writable), "unsorted", null)}
        >
          {/* In line with the folders of one space, or with the names of several. */}
          {!several && <span className="side-twist side-twist-blank" aria-hidden="true" />}
          <Link
            to={folderHref(what, several ? "" : (spaces[0]?.space ?? ""), "unsorted")}
            className="side-folder-link"
            onClick={onNavigate}
          >
            {/* A tray: where things wait until they are filed. */}
            <svg className="side-index-icon" width="13" height="13" viewBox="0 0 16 16" aria-hidden="true">
              <path d="M1.75 9.25 3.6 3.9a1 1 0 0 1 .95-.65h6.9a1 1 0 0 1 .95.65l1.85 5.35v2.5a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1v-2.5Zm0 0h3.5l.75 1.5h4l.75-1.5h3.5" />
            </svg>
            <span className="side-folder-name">Not in a folder</span>
            <span className="side-count">
              {spaces.reduce(
                (sum, item) => sum + (what === "files" ? item.unsorted_files : item.unsorted_artifacts),
                0,
              )}
            </span>
          </Link>
        </div>
      )}
    </div>
  );
}
