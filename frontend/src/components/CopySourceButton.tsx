/** Icon button that copies an artifact's source. Used in the app and on public link pages. */

import { useEffect, useState } from "react";

const SAID_MS = 2_000;

export function CopySourceButton({ source }: { source: string }) {
  const [said, setSaid] = useState<"Copied" | "Could not copy" | null>(null);

  useEffect(() => {
    if (said === null) return;
    const timer = window.setTimeout(() => setSaid(null), SAID_MS);
    return () => window.clearTimeout(timer);
  }, [said]);

  const failed = said === "Could not copy";
  return (
    <button
      type="button"
      className={failed ? undefined : "icon-button"}
      aria-label={said ?? "Copy source"}
      title={said ?? "Copy source"}
      onClick={() =>
        Promise.resolve()
          .then(() => navigator.clipboard.writeText(source))
          .then(
            () => setSaid("Copied"),
            () => setSaid("Could not copy"),
          )
      }
    >
      {failed ? (
        said
      ) : (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          {said === "Copied" ? (
            <path d="M5 12.5l4.5 4.5L19 7.5" />
          ) : (
            <>
              <rect x="9" y="9" width="11" height="11" rx="2" />
              <path d="M5 15H4a1 1 0 0 1-1-1V5a2 2 0 0 1 2-2h9a1 1 0 0 1 1 1v1" />
            </>
          )}
        </svg>
      )}
    </button>
  );
}
