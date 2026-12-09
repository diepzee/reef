/**
 * The Spaces screen's persisted view preference.
 * Defaults to `"graph"` so the memory graph is Reef's landing surface.
 * Accessed via `window.localStorage` so the module works under jsdom.
 */

export type SpacesView = "list" | "grid" | "graph";

const KEY = "reef.spacesView";

/** Read the persisted view, defaulting to `"graph"` for absent or unknown values. */
export function getSpacesView(): SpacesView {
  try {
    const stored = window.localStorage.getItem(KEY);
    return stored === "list" || stored === "grid" || stored === "graph"
      ? stored
      : "graph";
  } catch {
    return "graph";
  }
}

/** Persist the chosen view. Storage failures (private mode) are non-fatal. */
export function setSpacesView(view: SpacesView): void {
  try {
    window.localStorage.setItem(KEY, view);
  } catch {
    // Preference simply won't stick — acceptable.
  }
}
