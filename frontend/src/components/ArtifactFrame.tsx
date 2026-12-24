/**
 * Isolated frame that shows an `html`, `mermaid` or `react` artifact from the
 * viewer origin (`<view origin>/frame`, or `<view origin>/frame/data` when the
 * artifact keeps data and must not load outside CDN libraries).
 *
 * The iframe is locked with `sandbox="allow-scripts allow-forms"` (no `allow-same-origin`),
 * so its origin is opaque (`"null"`). Because of that, every message from the
 * viewer arrives with `event.origin === "null"`, and the app identifies the
 * viewer strictly by `event.source === iframe.contentWindow`. Messages from the
 * inner `srcdoc` frame, from another window, or with an unexpected shape or
 * stale `show` counter are ignored.
 */

import { useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";

import { clearFreezeMark, hasFreezeMark, setFreezeMark } from "../artifactFreezeGuard";
import {
  AppStorageQueue,
  validateAppStorageCall,
  type StorageBridge,
} from "../artifactStorage";
import { currentTheme, subscribeTheme } from "../theme";

export type FrameArtifactKind = "html" | "mermaid" | "react";

export interface ArtifactFrameProps {
  viewOrigin: string;
  kind: FrameArtifactKind;
  source: string;
  title: string;
  fullWindow?: boolean;
  /** Per-artifact-and-version localStorage key for the freeze guard. */
  guardKey?: string;
  /** True when the artifact keeps data: opens `/frame/data` with no CDN sites. */
  keepsData?: boolean;
  /** True when `reef:show` enables `window.storage` calls to bridge to the app. */
  dataEnabled?: boolean;
  /** App-side bridge answering validated `reef:storage` calls. */
  storageBridge?: StorageBridge;
  /** Per-artifact queue kept in the app outside this frame (survives theme switches and leaves). */
  storageQueue?: AppStorageQueue;
}

const MAX_HEIGHT = 20_000;
const MAX_FAILURE_LENGTH = 500;
const MAX_ID_LENGTH = 64;
/** How long the page must stand still, and how recently, to count as frozen. */
const FREEZE_MS = 2_000;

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
  guardKey,
  keepsData = false,
  dataEnabled = false,
  storageBridge,
  storageQueue,
}: ArtifactFrameProps) {
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const readyRef = useRef(false);
  const markedRef = useRef(false);
  const showRef = useRef(0);
  const mountedRef = useRef(true);
  const fallbackQueueRef = useRef<AppStorageQueue | null>(null);
  if (!storageQueue && storageBridge) {
    if (!fallbackQueueRef.current) {
      fallbackQueueRef.current = new AppStorageQueue(storageBridge);
    } else {
      fallbackQueueRef.current.setBridge(storageBridge);
    }
  }
  const activeQueue = storageQueue ?? (storageBridge ? fallbackQueueRef.current : null);
  const theme = useResolvedTheme();
  const [blocked, setBlocked] = useState<boolean>(() =>
    guardKey ? hasFreezeMark(guardKey) : false,
  );
  const [height, setHeight] = useState<number | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  const frameUrl = `${normalizeOrigin(viewOrigin)}${keepsData ? "/frame/data" : "/frame"}`;
  const payloadRef = useRef({ kind, source, theme, guardKey, dataEnabled, activeQueue });
  payloadRef.current = { kind, source, theme, guardKey, dataEnabled, activeQueue };

  function postShow(target: Window) {
    const {
      kind: k,
      source: s,
      theme: t,
      guardKey: gk,
      dataEnabled: de,
      activeQueue: queue,
    } = payloadRef.current;
    const nextShow = showRef.current + 1;
    showRef.current = nextShow;

    const sendNow = () => {
      if (!mountedRef.current || showRef.current !== nextShow) return;
      const liveTarget = iframeRef.current?.contentWindow;
      if (!liveTarget || liveTarget !== target) return;
      if (gk) {
        setFreezeMark(gk);
        markedRef.current = true;
      }
      const message: Record<string, unknown> = {
        type: "reef:show",
        show: nextShow,
        kind: k,
        source: s,
        theme: t,
      };
      if (de) message.data = true;
      liveTarget.postMessage(message, "*");
    };

    // A new `show` waits for any running or waiting writes of the previous `show`
    // so theme changes never lose a save or read stale data before it lands.
    if (de && queue && queue.hasPendingWrites()) {
      void queue.drainWritesForNextShow().then(sendNow);
    } else {
      sendNow();
    }
  }

  // Layout effects throughout: the viewer says "ready" once, and on a slow device
  // it can do so before ordinary effects run. These run before any message can.

  useLayoutEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  // Reset handshake state whenever the viewer URL or guard key changes.
  useLayoutEffect(() => {
    readyRef.current = false;
    if (showRef.current > 0) showRef.current += 1;
    setHeight(null);
    setFailed(null);
    setBlocked(guardKey ? hasFreezeMark(guardKey) : false);
  }, [frameUrl, guardKey]);

  // Clear the freeze mark on preview unmount (synchronously in layout cleanup)
  // and on pagehide, only if this mount wrote it and the page is not only just
  // coming out of a freeze: Firefox interrupts a spinning script on tab close
  // and still fires pagehide, which would erase the mark of a frozen tab. A
  // page that stood still and went on, such as after sleep, is not frozen.
  useLayoutEffect(() => {
    if (blocked || !guardKey) return;
    let lastBeat = performance.now();
    let stalledUntil = 0;
    const heartbeat = window.setInterval(() => {
      const now = performance.now();
      if (document.visibilityState === "visible" && now - lastBeat >= FREEZE_MS) {
        stalledUntil = now + FREEZE_MS;
      }
      lastBeat = now;
    }, 100);
    // A phone may drop a background tab without a word, so only a tab in view
    // holds the mark.
    function onVisibility() {
      if (document.visibilityState === "hidden") {
        clearIfHealthy();
      } else if (readyRef.current && guardKey && !markedRef.current) {
        setFreezeMark(guardKey);
        markedRef.current = true;
      }
      lastBeat = performance.now();
    }
    function clearIfHealthy() {
      if (!markedRef.current || !guardKey) return;
      const now = performance.now();
      if (now - lastBeat >= FREEZE_MS || now < stalledUntil) return;
      clearFreezeMark(guardKey);
      markedRef.current = false;
    }
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pagehide", clearIfHealthy);
    return () => {
      window.clearInterval(heartbeat);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("pagehide", clearIfHealthy);
      clearIfHealthy();
    };
  }, [blocked, guardKey]);

  // Listen for viewer messages strictly from this iframe's window.
  useLayoutEffect(() => {
    if (blocked) return;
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
        postShow(target);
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
        return;
      }

      if (msg.type === "reef:storage") {
        const reqShow = msg.show;
        const reqId = msg.id;
        if (typeof reqShow !== "number" || reqShow !== showRef.current) return;
        if (typeof reqId !== "string" || reqId.length === 0 || reqId.length > MAX_ID_LENGTH) {
          return;
        }
        const reply = (ok: boolean, result?: unknown, message?: string) => {
          if (!mountedRef.current || reqShow !== showRef.current) return;
          const liveTarget = iframeRef.current?.contentWindow;
          if (!liveTarget || liveTarget !== target) return;
          liveTarget.postMessage(
            {
              type: "reef:storage:result",
              show: reqShow,
              id: reqId,
              ok,
              ...(ok
                ? { result }
                : { message: (message || "Could not complete storage request.").slice(0, MAX_FAILURE_LENGTH) }),
            },
            "*",
          );
        };

        const queue = payloadRef.current.activeQueue;
        if (!payloadRef.current.dataEnabled || !queue) {
          reply(false, undefined, "This artifact does not keep data.");
          return;
        }
        const validated = validateAppStorageCall(msg);
        if (!validated.ok) {
          reply(false, undefined, validated.message);
          return;
        }

        // The queue lives outside the frame so writes run to completion in
        // strict order even across theme switches or page unmounts; answers
        // are only posted back if this exact `show` is still active.
        void queue
          .enqueue(validated.call)
          .then((outcome) => {
            if (outcome.ok) reply(true, outcome.result);
            else reply(false, undefined, outcome.message);
          })
          .catch(() => {
            reply(false, undefined, "Reef could not reach saved data right now.");
          });
      }
    }

    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [blocked]);

  // Re-send when the artifact source, kind, theme, or data mode changes after `reef:ready`.
  useLayoutEffect(() => {
    if (blocked || !readyRef.current) return;
    const target = iframeRef.current?.contentWindow;
    if (!target) return;
    setFailed(null);
    setHeight(null);
    postShow(target);
  }, [blocked, kind, source, theme, guardKey, dataEnabled]);

  if (blocked) {
    return (
      <div className="artifact-frame-wrap">
        <div className="notice artifact-frame-guard" role="alert">
          <p>This artifact may have stopped the page from responding last time.</p>
          <button
            type="button"
            onClick={() => {
              if (guardKey) clearFreezeMark(guardKey);
              setBlocked(false);
            }}
          >
            Show it anyway
          </button>
        </div>
      </div>
    );
  }

  const inlineStyle = fullWindow
    ? undefined
    : height !== null
      ? { height: `${height}px` }
      : failed !== null
        ? { height: "0px" }
        : undefined;

  const hidden = failed !== null && height === null && !fullWindow;

  return (
    <div className={`artifact-frame-wrap ${fullWindow ? "artifact-frame-wrap-full" : ""}`}>
      {failed !== null && (
        <div className="notice artifact-frame-error" role="alert">
          {failed}
        </div>
      )}
      <div className={`artifact-frame-shell ${hidden ? "artifact-frame-shell-hidden" : ""}`}>
        <iframe
          ref={iframeRef}
          className={`artifact-frame ${hidden ? "artifact-frame-hidden" : ""}`}
          src={frameUrl}
          sandbox="allow-scripts allow-forms"
          title={title}
          style={inlineStyle}
        />
      </div>
    </div>
  );
}
