/**
 * Every artifact the person may read, from `/api/artifacts`, newest first.
 *
 * It loads again after a change to the folders, which can move artifacts.
 */

import { useEffect, useState } from "react";

import { ApiError, apiGet } from "./api";
import type { ArtifactMeta } from "./types";
import { FOLDERS_CHANGED } from "./useFolders";

/**
 * Load the artifacts.
 *
 * @param enabled false skips loading, for places that show none now
 */
export function useArtifacts(enabled = true): { artifacts: ArtifactMeta[] | null; error: string | null } {
  const [artifacts, setArtifacts] = useState<ArtifactMeta[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const reload = () => setRevision((value) => value + 1);
    window.addEventListener(FOLDERS_CHANGED, reload);
    return () => window.removeEventListener(FOLDERS_CHANGED, reload);
  }, []);

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    apiGet<{ artifacts: ArtifactMeta[] }>("/api/artifacts")
      .then((found) => {
        if (cancelled) return;
        setArtifacts(found.artifacts);
        setError(null);
      })
      .catch((failure: unknown) => {
        // A 401 is already on its way to the login page.
        if (cancelled || (failure instanceof ApiError && failure.status === 401)) return;
        setError("could not load the artifacts");
      });
    return () => {
      cancelled = true;
    };
  }, [enabled, revision]);

  return { artifacts, error };
}

/**
 * Pick the artifacts in a folder and its subfolders, or those in no folder.
 *
 * @param space the space to look in; empty for all of them
 * @param folder a folder id, `unsorted`, or empty for everything
 * @param openedPath the path of that folder, or empty when it is not one
 */
export function inFolder(
  artifacts: ArtifactMeta[],
  space: string,
  folder: string,
  openedPath: string,
): ArtifactMeta[] {
  return artifacts.filter((artifact) => {
    if (space && artifact.space !== space) return false;
    if (!folder) return true;
    if (folder === "unsorted") return !artifact.folder;
    return (
      artifact.folder?.id === folder ||
      Boolean(openedPath && artifact.folder?.path.startsWith(`${openedPath}/`))
    );
  });
}

/** Say whether every word is in the title or the description. */
export function matchesWords(artifact: { title: string; description: string }, search: string): boolean {
  const text = `${artifact.title} ${artifact.description}`.toLowerCase();
  return search.toLowerCase().split(/\s+/).every((word) => text.includes(word));
}
