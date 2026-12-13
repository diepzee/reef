/**
 * The colour theme choice: follow the device, or force light or dark.
 *
 * `tokens.css` already draws dark under the device's own setting and under
 * `data-theme="dark"` on `<html>`, and light under `data-theme="light"`. So
 * "System" is the absence of the attribute, and following the device live
 * needs no code here.
 *
 * The choice is kept in localStorage. The inline script in `index.html`
 * reads the same key before the stylesheet loads, so a reload never flashes
 * the other theme; keep the key and the two values in step with it.
 */

export type ThemeChoice = "system" | "light" | "dark";

export const THEME_KEY = "reef-theme";

const listeners = new Set<() => void>();

function parse(value: string | null | undefined): ThemeChoice {
  return value === "light" || value === "dark" ? value : "system";
}

/** The stored choice. Anything else in the key, or no storage, is "system". */
export function storedTheme(): ThemeChoice {
  try {
    return parse(window.localStorage.getItem(THEME_KEY));
  } catch {
    return "system";
  }
}

/** The choice in force on this document. */
export function currentTheme(): ThemeChoice {
  return parse(document.documentElement.getAttribute("data-theme"));
}

function applyTheme(choice: ThemeChoice) {
  if (choice === "system") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.setAttribute("data-theme", choice);
  for (const notify of listeners) notify();
}

/**
 * Apply a choice at once and remember it.
 *
 * Storage can be missing or refuse writes (private mode). The choice then
 * holds for this visit only, which is the best that can be done.
 */
export function setTheme(choice: ThemeChoice) {
  applyTheme(choice);
  try {
    if (choice === "system") window.localStorage.removeItem(THEME_KEY);
    else window.localStorage.setItem(THEME_KEY, choice);
  } catch {
    // Applied above; only the remembering is lost.
  }
}

/**
 * Tell `notify` when the choice changes, here or in another tab.
 *
 * Shaped for `useSyncExternalStore`, with `currentTheme` as the snapshot.
 */
export function subscribeTheme(notify: () => void): () => void {
  function onStorage(event: StorageEvent) {
    // A null key is `localStorage.clear()`, which drops the choice too.
    if (event.key !== null && event.key !== THEME_KEY) return;
    applyTheme(storedTheme());
  }
  listeners.add(notify);
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(notify);
    window.removeEventListener("storage", onStorage);
  };
}
