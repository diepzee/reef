/** The form that moves chosen files or artifacts to a folder of their space. */

import { useState } from "react";

import type { FolderSpace } from "../useFolders";

export function MoveTo({ what, count, spaces, busy, onMove, onCancel }: {
  what: "file" | "artifact";
  count: number;
  /** The space everything chosen is in; empty when they are in several. */
  spaces: FolderSpace[];
  busy: boolean;
  /** Gets the folder's id, or null for no folder. */
  onMove: (folder: string | null) => void;
  onCancel: () => void;
}) {
  const [destination, setDestination] = useState("");
  return (
    <form
      className="files-move"
      aria-label={`Move ${what}s`}
      onSubmit={(event) => {
        event.preventDefault();
        onMove(destination || null);
      }}
    >
      <label>
        Move {count} {count === 1 ? what : `${what}s`} to
        <select
          autoFocus
          aria-label="Destination folder"
          value={destination}
          onChange={(event) => setDestination(event.target.value)}
        >
          <option value="">Not in a folder</option>
          {spaces.map((item) => (
            <optgroup key={item.space} label={item.space}>
              {item.folders.map((entry) => (
                <option key={entry.id} value={entry.id}>
                  {entry.path}
                </option>
              ))}
            </optgroup>
          ))}
        </select>
      </label>
      <button disabled={busy} type="submit" className="primary">
        Move
      </button>
      <button disabled={busy} type="button" onClick={onCancel}>
        Cancel
      </button>
    </form>
  );
}
