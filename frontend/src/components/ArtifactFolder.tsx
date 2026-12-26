/** The folder of one artifact, on its own page: a choice, or for a viewer a name. */

import { useEffect, useState } from "react";

import { apiSend } from "../api";
import { announceFoldersChanged, useFolders } from "../useFolders";

export function ArtifactFolder({ space, id, folder }: {
  space: string;
  id: string;
  /** The folder's path as the page loaded it; empty when it is in none. */
  folder: string;
}) {
  const { spaces } = useFolders(true);
  const [path, setPath] = useState(folder);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setPath(folder), [folder]);

  const home = spaces.find((item) => item.space === space);
  if (!home) return null;
  if (!home.writable) return path ? <p className="muted">Folder: {path}</p> : null;
  // Without a folder there is nothing to choose; the page of the space makes them.
  if (home.folders.length === 0) return null;

  async function move(next: string) {
    setBusy(true);
    setError(null);
    try {
      const target = home?.folders.find((entry) => entry.path === next)?.id ?? null;
      await apiSend("POST", "/api/artifacts/move", { artifacts: [id], folder_id: target });
      setPath(next);
      announceFoldersChanged();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Could not move this artifact.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <label className="artifact-folder">
        Folder
        <select value={path} disabled={busy} onChange={(event) => void move(event.target.value)}>
          <option value="">Not in a folder</option>
          {home.folders.map((entry) => (
            <option key={entry.id} value={entry.path}>
              {entry.path}
            </option>
          ))}
        </select>
      </label>
      {error && (
        <div role="alert" className="notice">
          {error}
        </div>
      )}
    </>
  );
}
