/** Moving files and artifacts to a folder together, by hand or by dragging. */

import { apiSend } from "./api";

/** What moves: files by their storage key, artifacts by their id. */
export interface Moving {
  files: string[];
  artifacts: string[];
}

/** The type of what is dragged from the list to a folder. */
const DRAGGED = "application/reef-items";

export function startDrag(event: React.DragEvent, moving: Moving): void {
  event.dataTransfer.setData(DRAGGED, JSON.stringify(moving));
}

/** Read what was dropped; null for a drag that did not start in the list. */
export function dropped(event: React.DragEvent): Moving | null {
  try {
    const found = JSON.parse(event.dataTransfer.getData(DRAGGED));
    return Array.isArray(found.files) && Array.isArray(found.artifacts) ? found : null;
  } catch {
    return null;
  }
}

/**
 * Move things to a folder of their space, or with null out of any folder.
 *
 * Each kind moves whole or not at all; the server refuses what may not move.
 */
export async function moveTo(folder: string | null, { files, artifacts }: Moving): Promise<void> {
  if (files.length > 0) await apiSend("POST", "/api/files/move", { keys: files, folder_id: folder });
  if (artifacts.length > 0) await apiSend("POST", "/api/artifacts/move", { artifacts, folder_id: folder });
}
