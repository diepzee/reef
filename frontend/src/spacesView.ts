/**
 * The Spaces screen's persisted view preference.
 * Defaults to `"graph"` so the memory graph is Reef's landing surface.
 * Accessed via `window.localStorage` so the module works under jsdom.
 */

export type SpacesView = "list" | "grid" | "graph";

const KEY = "reef.spacesView";

/** Default view: graph on desktop, scannable list on narrow phone screens. */
function defaultSpacesView(): SpacesView {
  if (typeof window !== "undefined" && window.innerWidth > 0 && window.innerWidth < 900) {
    return "list";
  }
  return "graph";
}

/** Read the persisted view, falling back to graph on desktop or list on phones. */
export function getSpacesView(): SpacesView {
  try {
    const stored = window.localStorage.getItem(KEY);
    return stored === "list" || stored === "grid" || stored === "graph"
      ? stored
      : defaultSpacesView();
  } catch {
    return defaultSpacesView();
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
