/** Moving engrams, files and artifacts to a folder together, by hand or by dragging. */

import { apiSend } from "./api";

/** What moves: the stable reference of each selected item. */
export interface Moving {
  refs: string[];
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
    return Array.isArray(found.refs) && found.refs.every((ref: unknown) => typeof ref === "string") ? found : null;
  } catch {
    return null;
  }
}

/**
 * Move things to a folder of their space, or with null out of any folder.
 *
 * The whole selection moves or nothing does; the server refuses what may not move.
 */
export async function moveTo(folder: string | null, { refs }: Moving): Promise<void> {
  if (refs.length > 0) await apiSend("POST", "/api/items/move", { refs, folder_id: folder });
}
