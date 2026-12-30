/**
 * The folders of every space the person can see. A folder holds files and
 * artifacts.
 *
 * Several parts of a page show them, so a change made in one is announced on
 * `window` and all load again.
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
  engram_count?: number;
  total_engram_count?: number;
}

export interface FolderSpace {
  space: string;
  writable: boolean;
  total_files: number;
  unsorted_files: number;
  total_artifacts: number;
  unsorted_artifacts: number;
  total_engrams?: number;
  unsorted_engrams?: number;
  folders: FileFolder[];
}

/** The event that says folders, or what is in them, changed. */
export const FOLDERS_CHANGED = "reef:folders-changed";

/** Tell every listener that folders, or what is in them, changed. */
export function announceFoldersChanged(): void {
  window.dispatchEvent(new window.Event(FOLDERS_CHANGED));
}

/** The address of a space's page with one folder open; without one, the page itself. */
export function folderHref(space: string, folder: string): string {
  const page = `/s/${encodeURIComponent(space)}`;
  return folder ? `${page}?${new URLSearchParams({ folder })}` : page;
}

/**
 * Name the folder something is in, as seen from the folder that is open.
 *
 * Inside "House", what is in "House/Contracts" is marked "Contracts". What is
 * directly in the open folder gets no mark.
 */
export function folderSeenFrom(
  thing: { folder?: { id: string; path: string } | null },
  opened: string,
  openedPath: string,
): string | null {
  if (!thing.folder || thing.folder.id === opened) return null;
  const { path } = thing.folder;
  return openedPath && path.startsWith(`${openedPath}/`) ? path.slice(openedPath.length + 1) : path;
}

export type StorageUsage = { used_bytes: number; limit_bytes: number; remaining_bytes: number; owned_spaces: string[] };

interface Loaded {
  pending: boolean;
  storage: StorageUsage | null;
  spaces: FolderSpace[];
  /** The most bytes one file may have; null until it is known. */
  maxFileBytes: number | null;
  failed: boolean;
}

/** An answer this young is used again, so opening one page asks once. */
const FRESH_MS = 5000;

const NOTHING: Loaded = { pending: true, storage: null, spaces: [], maxFileBytes: null, failed: false };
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
  apiGet<{ spaces: FolderSpace[]; max_file_bytes?: number; storage?: StorageUsage }>("/api/folders")
    .then((found) => settle({ pending: false, storage: found.storage ?? null, spaces: found.spaces, maxFileBytes: found.max_file_bytes ?? null, failed: false }))
    .catch(() => {
      settle({ ...loaded, pending: false, failed: true });
      if (mine === latest) askedAt = -Infinity;
    });
}

/**
 * The folder trees, shared by every place that shows them, and loaded again
 * after every change. The answer is dropped when no place shows it.
 *
 * @returns the trees per space, and whether loading failed
 */
export function useFolders(): Loaded {
  const [shown, setShown] = useState(loaded);

  useEffect(() => {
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
  }, []);

  return shown;
}
