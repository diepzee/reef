/**
 * Tracks browser text selection inside a selectable artifact container
 * (Source, Markdown document, or Slide) and maps it to a verbatim substring
 * of the artifact's raw source so the person can comment on that passage.
 */

import { useEffect, useState, type RefObject } from "react";

import { matchQuoteInSource } from "./commentQuote";

export interface PassageSelection {
  selectedQuote: string | null;
  selectionTooLong: boolean;
}

export function usePassageSelection(
  containerRef: RefObject<HTMLElement | null>,
  source: string,
  enabled: boolean,
): PassageSelection {
  const [state, setState] = useState<PassageSelection>({
    selectedQuote: null,
    selectionTooLong: false,
  });

  useEffect(() => {
    if (!enabled) {
      setState((prev) =>
        prev.selectedQuote !== null || prev.selectionTooLong
          ? { selectedQuote: null, selectionTooLong: false }
          : prev,
      );
      return;
    }

    function readSelection() {
      const container = containerRef.current;
      const sel = window.getSelection();
      if (!container || !sel || sel.isCollapsed || sel.rangeCount === 0) {
        setState((prev) =>
          prev.selectedQuote !== null || prev.selectionTooLong
            ? { selectedQuote: null, selectionTooLong: false }
            : prev,
        );
        return;
      }
      const range = sel.getRangeAt(0);
      if (
        !container.contains(range.startContainer) ||
        !container.contains(range.endContainer)
      ) {
        setState((prev) =>
          prev.selectedQuote !== null || prev.selectionTooLong
            ? { selectedQuote: null, selectionTooLong: false }
            : prev,
        );
        return;
      }
      const match = matchQuoteInSource(sel.toString(), source);
      if (match.status === "ok") {
        setState({ selectedQuote: match.quote, selectionTooLong: false });
      } else if (match.status === "too_long") {
        setState({ selectedQuote: null, selectionTooLong: true });
      } else {
        setState({ selectedQuote: null, selectionTooLong: false });
      }
    }

    readSelection();
    document.addEventListener("selectionchange", readSelection);
    return () => document.removeEventListener("selectionchange", readSelection);
  }, [containerRef, source, enabled]);

  return state;
}
