/**
 * The folders of every space the person can see, shared by the sidebar, the
 * Files page and the Artifacts page. A folder holds both kinds.
 *
 * These render in different parts of the shell, so a change made in one
 * is announced on `window` and both load again.
 */

import { useEffect, useState } from "react";

import { apiGet } from "./api";

export interface FileFolder {
  id: string;
  name: string;
  path: string;
  parent_id: string | null;
  depth: number;
  file_count: number;
  total_file_count: number;
  artifact_count: number;
  total_artifact_count: number;
}

export interface FolderSpace {
  space: string;
  writable: boolean;
  total_files: number;
  unsorted_files: number;
  total_artifacts: number;
  unsorted_artifacts: number;
  folders: FileFolder[];
}

/** The event that says folders, or what is in them, changed. */
export const FOLDERS_CHANGED = "reef:folders-changed";

/** Tell every listener that folders, or what is in them, changed. */
export function announceFoldersChanged(): void {
  window.dispatchEvent(new window.Event(FOLDERS_CHANGED));
}

/** A folder holds both kinds; each has its own page and its own tree. */
export type FolderPage = "files" | "artifacts";

/** The address of a page showing one folder of one space. */
export function folderHref(page: FolderPage, space: string, folder: string): string {
  const params = new URLSearchParams();
  if (space) params.set("space", space);
  if (folder) params.set("folder", folder);
  const query = params.toString();
  return query ? `/${page}?${query}` : `/${page}`;
}

interface Loaded {
  spaces: FolderSpace[];
  failed: boolean;
}

/** An answer this young is used again, so opening one page asks once. */
const FRESH_MS = 5000;

const NOTHING: Loaded = { spaces: [], failed: false };
let loaded = NOTHING;
let askedAt = -Infinity;
let latest = 0;
const listeners = new Set<(loaded: Loaded) => void>();

/** Load the trees for every place that shows them. Only the newest answer counts. */
function load(): void {
  const mine = ++latest;
  askedAt = Date.now();
  const settle = (next: Loaded) => {
    if (mine !== latest) return;
    loaded = next;
    for (const listener of listeners) listener(loaded);
  };
  apiGet<{ spaces: FolderSpace[] }>("/api/folders")
    .then((found) => settle({ spaces: found.spaces, failed: false }))
    .catch(() => {
      settle({ spaces: loaded.spaces, failed: true });
      if (mine === latest) askedAt = -Infinity;
    });
}

/**
 * The folder trees, shared by every place that shows them, and loaded again
 * after every change. The answer is dropped when no place shows it.
 *
 * @param enabled false skips loading, for places that show no folders now
 * @returns the trees per space, and whether loading failed
 */
export function useFolders(enabled: boolean): Loaded {
  const [shown, setShown] = useState(loaded);

  useEffect(() => {
    if (!enabled) return;
    if (listeners.size === 0) window.addEventListener(FOLDERS_CHANGED, load);
    listeners.add(setShown);
    setShown(loaded);
    if (Date.now() - askedAt > FRESH_MS) load();
    return () => {
      listeners.delete(setShown);
      if (listeners.size > 0) return;
      window.removeEventListener(FOLDERS_CHANGED, load);
      loaded = NOTHING;
      askedAt = -Infinity;
      latest += 1;
    };
  }, [enabled]);

  return shown;
}
