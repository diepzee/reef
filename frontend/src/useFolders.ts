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

/**
 * Load the folder trees, and load them again after every change.
 *
 * @param enabled false skips loading, for places that show no folders now
 * @returns the trees per space, and whether loading failed
 */
export function useFolders(enabled: boolean): { spaces: FolderSpace[]; failed: boolean } {
  const [spaces, setSpaces] = useState<FolderSpace[]>([]);
  const [failed, setFailed] = useState(false);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const bump = () => setRevision((value) => value + 1);
    window.addEventListener(FOLDERS_CHANGED, bump);
    return () => window.removeEventListener(FOLDERS_CHANGED, bump);
  }, []);

  useEffect(() => {
    if (!enabled) return;
    let stale = false;
    apiGet<{ spaces: FolderSpace[] }>("/api/folders")
      .then((found) => {
        if (stale) return;
        setSpaces(found.spaces);
        setFailed(false);
      })
      .catch(() => {
        if (!stale) setFailed(true);
      });
    return () => {
      stale = true;
    };
  }, [enabled, revision]);

  return { spaces, failed };
}
