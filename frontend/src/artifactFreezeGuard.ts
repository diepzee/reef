/**
 * Freeze guard for frame-rendered artifacts (`html`, `mermaid`, `react`).
 *
 * Before the app sends `reef:show`, it writes a mark for the artifact and
 * version in localStorage; it clears the mark on preview unmount and on
 * `pagehide`. A tab frozen by an endless loop never reaches either cleanup, so
 * reopening the same artifact version sees the mark and holds the frame back
 * until the reader explicitly chooses "Show it anyway".
 *
 * When localStorage is unavailable (private mode or blocked storage), every
 * operation degrades silently so the viewer behaves as without the guard.
 */

const PREFIX = "reef.artifact-running:";

export function freezeKey(space: string, id: string, version: number): string {
  return `${PREFIX}${space}/${id}@${version}`;
}

export function hasFreezeMark(key: string): boolean {
  try {
    return window.localStorage.getItem(key) === "1";
  } catch {
    return false;
  }
}

export function setFreezeMark(key: string): void {
  try {
    window.localStorage.setItem(key, "1");
  } catch {
    // Storage unavailable; behave as without the guard.
  }
}

export function clearFreezeMark(key: string): void {
  try {
    window.localStorage.removeItem(key);
  } catch {
    // Storage unavailable; nothing to remove.
  }
}
