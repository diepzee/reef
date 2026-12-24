/**
 * Isolated frame that shows an `html`, `mermaid` or `react` artifact from the
 * viewer origin (`<view origin>/frame`).
 *
 * The iframe is locked with `sandbox="allow-scripts"` (no `allow-same-origin`),
 * so its origin is opaque (`"null"`). Because of that, every message from the
 * viewer arrives with `event.origin === "null"`, and the app identifies the
 * viewer strictly by `event.source === iframe.contentWindow`. Messages from the
 * inner `srcdoc` frame, from another window, or with an unexpected shape are
 * ignored.
 */

import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import { currentTheme, subscribeTheme } from "../theme";

export type FrameArtifactKind = "html" | "mermaid" | "react";

export interface ArtifactFrameProps {
  viewOrigin: string;
  kind: FrameArtifactKind;
  source: string;
  title: string;
  fullWindow?: boolean;
}

const MAX_HEIGHT = 20_000;
const MAX_FAILURE_LENGTH = 500;

function resolvedTheme(): "light" | "dark" {
  const choice = currentTheme();
  if (choice === "light" || choice === "dark") return choice;
  if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  return "light";
}

function subscribeResolvedTheme(notify: () => void): () => void {
  const stopTheme = subscribeTheme(notify);
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return stopTheme;
  }
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  media.addEventListener("change", notify);
  return () => {
    stopTheme();
    media.removeEventListener("change", notify);
  };
}

function useResolvedTheme(): "light" | "dark" {
  return useSyncExternalStore(subscribeResolvedTheme, resolvedTheme, () => "light");
}

function normalizeOrigin(origin: string): string {
  return origin.replace(/\/+$/, "");
}

export function ArtifactFrame({
  viewOrigin,
  kind,
  source,
  title,
  fullWindow = false,
}: ArtifactFrameProps) {
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const readyRef = useRef(false);
  const theme = useResolvedTheme();
  const [height, setHeight] = useState<number | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  const frameUrl = `${normalizeOrigin(viewOrigin)}/frame`;
  const payloadRef = useRef({ kind, source, theme });
  payloadRef.current = { kind, source, theme };

  // Reset handshake state whenever the viewer URL itself changes.
  useEffect(() => {
    readyRef.current = false;
    setHeight(null);
    setFailed(null);
  }, [frameUrl]);

  // Listen for viewer messages strictly from this iframe's window.
  useEffect(() => {
    function onMessage(event: MessageEvent) {
      const target = iframeRef.current?.contentWindow;
      if (!target || event.source !== target) return;
      if (event.origin !== "null") return;
      const data = event.data;
      if (typeof data !== "object" || data === null) return;
      const msg = data as Record<string, unknown>;

      if (msg.type === "reef:ready") {
        readyRef.current = true;
        setFailed(null);
        const { kind: k, source: s, theme: t } = payloadRef.current;
        target.postMessage({ type: "reef:show", kind: k, source: s, theme: t }, "*");
        return;
      }

      if (msg.type === "reef:height") {
        const next = msg.height;
        if (typeof next === "number" && Number.isFinite(next) && next >= 0 && next <= MAX_HEIGHT) {
          setHeight(next);
        }
        return;
      }

      if (msg.type === "reef:failed") {
        if (typeof msg.message !== "string") return;
        const text = msg.message.trim().slice(0, MAX_FAILURE_LENGTH);
        setFailed(text || "Could not show this artifact.");
      }
    }

    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, []);

  // Re-send when the artifact source, kind, or theme changes after `reef:ready`.
  useEffect(() => {
    if (!readyRef.current) return;
    const target = iframeRef.current?.contentWindow;
    if (!target) return;
    setFailed(null);
    setHeight(null);
    target.postMessage({ type: "reef:show", kind, source, theme }, "*");
  }, [kind, source, theme]);

  const inlineStyle = fullWindow
    ? undefined
    : height !== null
      ? { height: `${height}px` }
      : failed !== null
        ? { height: "0px" }
        : undefined;

  return (
    <div className={`artifact-frame-wrap ${fullWindow ? "artifact-frame-wrap-full" : ""}`}>
      {failed !== null && (
        <div className="notice artifact-frame-error" role="alert">
          {failed}
        </div>
      )}
      <iframe
        ref={iframeRef}
        className={`artifact-frame ${failed !== null && height === null && !fullWindow ? "artifact-frame-hidden" : ""}`}
        src={frameUrl}
        sandbox="allow-scripts"
        title={title}
        style={inlineStyle}
      />
    </div>
  );
}
