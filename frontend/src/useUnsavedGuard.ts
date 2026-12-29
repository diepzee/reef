/**
 * Warns before leaving the page (browser unload, in-app link click, or browser
 * Back/Forward navigation) while any draft on the page is unsaved.
 *
 * Links carrying a `download` attribute are ignored so starting a file download
 * never interrupts the person with a leave prompt.
 *
 * Because `popstate` targets `window` directly (AT_TARGET phase), browsers run
 * listeners in registration order regardless of `capture`. Registering one
 * module-level listener before `BrowserRouter` mounts guarantees our check runs
 * before React Router's `popstate` handler in Chromium, Firefox and WebKit.
 */

import { useEffect } from "react";

export const UNSAVED_WARNING = "You have unsaved changes. Leave without saving?";

function historyIdx(): number {
  const state = window.history.state as { idx?: unknown } | null;
  return typeof state?.idx === "number" ? state.idx : 0;
}

interface GuardState {
  active: number;
  currentIdx: number;
  reverting: boolean;
  warning: string;
}

const guard: GuardState = {
  active: 0,
  currentIdx: 0,
  reverting: false,
  warning: UNSAVED_WARNING,
};

function onWindowPopState(event: PopStateEvent): void {
  if (guard.reverting) {
    guard.reverting = false;
    event.stopImmediatePropagation();
    return;
  }
  if (guard.active <= 0) return;
  const nextIdx = historyIdx();
  if (nextIdx === guard.currentIdx) return;
  if (window.confirm(guard.warning)) {
    guard.currentIdx = nextIdx;
    return;
  }
  event.stopImmediatePropagation();
  guard.reverting = true;
  window.history.go(guard.currentIdx - nextIdx);
}

if (typeof window !== "undefined") {
  window.addEventListener("popstate", onWindowPopState, true);
}

export function useUnsavedGuard(dirty: boolean, warning = UNSAVED_WARNING): void {
  useEffect(() => {
    if (!dirty) return;
    if (guard.active === 0) {
      guard.currentIdx = historyIdx();
      guard.reverting = false;
    }
    guard.active += 1;
    guard.warning = warning;

    function onBeforeUnload(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = "";
    }

    function onDocumentClick(event: MouseEvent) {
      if (
        event.defaultPrevented ||
        event.button !== 0 ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey
      ) {
        return;
      }
      const anchor = (event.target as Element | null)?.closest(
        "a[href]",
      ) as HTMLAnchorElement | null;
      if (!anchor) return;
      if (anchor.hasAttribute("download")) return;
      if (anchor.target && anchor.target !== "_self") return;
      const href = anchor.getAttribute("href") ?? "";
      if (!href || href.startsWith("#")) return;
      if (!window.confirm(warning)) {
        event.preventDefault();
        event.stopPropagation();
      }
    }

    window.addEventListener("beforeunload", onBeforeUnload);
    document.addEventListener("click", onDocumentClick, true);
    return () => {
      guard.active = Math.max(0, guard.active - 1);
      window.removeEventListener("beforeunload", onBeforeUnload);
      document.removeEventListener("click", onDocumentClick, true);
    };
  }, [dirty, warning]);
}
