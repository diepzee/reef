/** A destination for Home's create actions. Never default to a shared space. */
import { useState } from "react";

import { announceFoldersChanged, useFolders, type FileFolder } from "../useFolders";

export function useWriteSpace() {
  const { spaces, failed, maxFileBytes } = useFolders();
  const [chosen, setSpace] = useState<string | null>(null);
  const [filed, setFiled] = useState<{ space: string; folder: FileFolder } | null>(null);
  const writable = spaces.filter((entry) => entry.writable);
  const space = chosen ?? writable.find((entry) => entry.space === "personal")?.space ?? "";
  const folders = writable.find((entry) => entry.space === space)?.folders ?? [];
  const folder = filed?.space === space ? filed.folder : undefined;
  const missingFolder = Boolean(folder && !folders.some((entry) => entry.id === folder.id));
  return {
    space,
    setSpace: (next: string) => { setSpace(next); setFiled(null); },
    folder,
    setFolder: (id: string) => {
      const next = folders.find((entry) => entry.id === id);
      setFiled(next ? { space, folder: next } : null);
    },
    missingFolder,
    spaces: writable,
    failed,
    loading: spaces.length === 0 && maxFileBytes === null && !failed,
    available: !failed && !missingFolder && writable.some((entry) => entry.space === space),
  };
}

export function WriteSpace({ space, setSpace, folder, setFolder, spaces, failed, loading, missingFolder, disabled = false }: ReturnType<typeof useWriteSpace> & {
  disabled?: boolean;
}) {
  if (failed) return (
    <div role="alert" className="notice">
      <p>Could not load your spaces.</p>
      <button type="button" onClick={announceFoldersChanged}>Try again</button>
    </div>
  );
  if (loading) return <p role="status" className="muted">Loading your spaces…</p>;
  if (spaces.length === 0) return <p>You have no spaces where you can add things.</p>;
  return (
    <div className="write-space">
      <label htmlFor="write-space">Space</label>
      <select
        id="write-space"
        value={space}
        disabled={disabled}
        aria-describedby="write-space-hint"
        onChange={(event) => setSpace(event.target.value)}
      >
        <option value="" disabled>Choose a space</option>
        {spaces.map((entry) => <option key={entry.space} value={entry.space}>{entry.space}</option>)}
      </select>
      {space && <>
        <label htmlFor="write-folder">Folder</label>
        <select id="write-folder" value={folder?.id ?? ""} disabled={disabled} onChange={(event) => setFolder(event.target.value)}>
          <option value="">Not in a folder</option>
          {missingFolder && <option value={folder!.id} disabled>{folder!.path} (unavailable)</option>}
          {spaces.find((entry) => entry.space === space)?.folders.map((entry) => <option key={entry.id} value={entry.id}>{entry.path}</option>)}
        </select>
      </>}
      {missingFolder && <p role="alert">This folder is no longer available. Choose another folder.</p>}
      <p id="write-space-hint" className="muted">
        {space === "personal" ? "Only you can see what you add here."
          : space ? `Everyone in ${space} can see what you add here.`
          : "Choose where to keep this."}
      </p>
    </div>
  );
}
