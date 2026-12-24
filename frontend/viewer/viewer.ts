/**
 * The viewer page served from `view.reefwith.me/frame` and `/frame/data`.
 *
 * It learns the app origin from `<meta name="reef-app-origin">`, where the
 * server replaces `__REEF_APP_ORIGIN__` per response. While the placeholder is
 * still there (or invalid), the viewer stays inert and shows nothing.
 *
 * It accepts `{ type: "reef:show", show, kind, source, theme, data }` only when
 * `event.source === window.parent` and `event.origin === appOrigin`, mounts the
 * artifact inside an inner `srcdoc` iframe with only `allow-scripts` and
 * `allow-forms`, forwards validated height/failure/image messages back to
 * `appOrigin`, and relays validated, rate-bounded `window.storage` calls when
 * `data: true`.
 */

import { buildSrcdoc, canvasTheme, type Theme, type ViewerKind } from "./srcdoc";
import { StorageQueue, validateStorageCall } from "./storage";

const PLACEHOLDER = "__REEF_APP_ORIGIN__";
const MAX_HEIGHT = 20_000;
const MAX_MESSAGE_LENGTH = 500;
const MAX_ID_LENGTH = 64;
/** A drawing larger than this is refused rather than copied between windows. */
const MAX_IMAGE_LENGTH = 5_000_000;
const VALID_KINDS = new Set<string>(["html", "mermaid", "react"]);

/** Read and validate the app origin stamped by the server into `<meta>`. */
export function readAppOrigin(doc: Document): string | null {
  const meta = doc.querySelector('meta[name="reef-app-origin"]');
  const raw = meta?.getAttribute("content")?.trim() ?? "";
  if (!raw || raw.includes(PLACEHOLDER)) return null;
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    if (parsed.origin !== raw) return null;
    return parsed.origin;
  } catch {
    return null;
  }
}

function randomToken(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

function clampHeight(value: unknown): number | null {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  if (value < 0) return 0;
  return Math.min(MAX_HEIGHT, Math.ceil(value));
}

function cleanMessage(value: unknown, fallback = "Could not show this artifact."): string {
  const text = typeof value === "string" ? value.trim() : "";
  return (text || fallback).slice(0, MAX_MESSAGE_LENGTH);
}

export function startViewer(): void {
  const appOrigin = readAppOrigin(document);
  if (appOrigin === null) return;

  // In a sandboxed iframe, `window.origin` is opaque ("null"),
  // while `window.location.href` still holds `<view origin>/frame` or `/frame/data`.
  let viewOrigin: string;
  try {
    viewOrigin = new URL(window.location.href).origin;
  } catch {
    return;
  }

  let currentFrame: HTMLIFrameElement | null = null;
  let currentToken: string | null = null;
  let currentShow = 0;
  let currentDataEnabled = false;
  let pendingRender: { source: string; theme: Theme; image: boolean } | null = null;

  function sendToApp(message: Record<string, unknown>) {
    window.parent.postMessage(message, appOrigin!);
  }

  function replyStorageToInner(id: string, ok: boolean, result?: unknown, message?: string) {
    if (!currentFrame || !currentFrame.contentWindow || currentToken === null) return;
    currentFrame.contentWindow.postMessage(
      {
        type: "reef:inner:storage:result",
        token: currentToken,
        id,
        ok,
        ...(ok ? { result } : { message: cleanMessage(message, "Could not complete storage request.") }),
      },
      "*",
    );
  }

  const storageQueue = new StorageQueue(
    (show, id, call) => {
      sendToApp({
        type: "reef:storage",
        show,
        id,
        op: call.op,
        key: call.key ?? null,
        value: call.value ?? null,
        prefix: call.prefix ?? "",
        shared: call.shared,
      });
    },
    (id, ok, result, message) => {
      replyStorageToInner(id, ok, result, message);
    },
  );

  function clearFrame() {
    if (currentFrame) {
      currentFrame.remove();
      currentFrame = null;
    }
    currentToken = null;
    currentDataEnabled = false;
    pendingRender = null;
    storageQueue.reset(currentShow);
  }

  function show(
    showNum: number,
    kind: ViewerKind,
    source: string,
    theme: Theme,
    image: boolean,
    dataEnabled: boolean,
  ) {
    currentShow = showNum;
    clearFrame();
    const token = randomToken();
    currentToken = token;
    currentDataEnabled = dataEnabled && (kind === "html" || kind === "react");
    pendingRender = kind === "html" ? null : { source, theme, image };

    const iframe = document.createElement("iframe");
    iframe.setAttribute("sandbox", "allow-scripts allow-forms");
    iframe.setAttribute("title", "Artifact preview");
    iframe.style.backgroundColor =
      canvasTheme(kind, source, theme) === "dark" ? "#0a0a0a" : "#ffffff";
    iframe.srcdoc = buildSrcdoc(kind, source, theme, viewOrigin, token, currentDataEnabled);
    document.body.appendChild(iframe);
    currentFrame = iframe;
  }

  window.addEventListener("message", (event: MessageEvent) => {
    const data = event.data;
    if (typeof data !== "object" || data === null) return;

    if (event.source === window.parent && event.origin === appOrigin) {
      const msg = data as Record<string, unknown>;
      if (msg.type === "reef:show") {
        if (typeof msg.kind !== "string" || typeof msg.source !== "string") return;
        if (msg.theme !== "light" && msg.theme !== "dark") return;
        const nextShow =
          typeof msg.show === "number" && Number.isFinite(msg.show) ? msg.show : currentShow + 1;
        if (!VALID_KINDS.has(msg.kind)) {
          currentShow = nextShow;
          clearFrame();
          sendToApp({ type: "reef:failed", message: "Reef cannot show this kind of artifact." });
          return;
        }
        show(
          nextShow,
          msg.kind as ViewerKind,
          msg.source,
          msg.theme,
          msg.image === true,
          msg.data === true,
        );
        return;
      }

      if (msg.type === "reef:storage:result") {
        if (typeof msg.show !== "number" || msg.show !== currentShow) return;
        if (typeof msg.id !== "string" || msg.id.length === 0 || msg.id.length > MAX_ID_LENGTH) {
          return;
        }
        if (typeof msg.ok !== "boolean") return;
        storageQueue.complete(
          msg.show,
          msg.id,
          msg.ok,
          msg.result,
          typeof msg.message === "string" ? msg.message : undefined,
        );
        return;
      }
      return;
    }

    if (currentFrame && event.source === currentFrame.contentWindow && currentToken !== null) {
      const msg = data as Record<string, unknown>;
      if (msg.token !== currentToken) return;
      if (msg.type === "reef:inner:ready" && pendingRender !== null) {
        const payload = pendingRender;
        pendingRender = null;
        currentFrame.contentWindow?.postMessage(
          {
            type: "reef:inner:render",
            token: currentToken,
            source: payload.source,
            theme: payload.theme,
            image: payload.image,
          },
          "*",
        );
        return;
      }
      if (msg.type === "reef:inner:height") {
        const height = clampHeight(msg.height);
        if (height !== null) sendToApp({ type: "reef:height", height });
        return;
      }
      if (msg.type === "reef:inner:image") {
        if (typeof msg.svg === "string" && msg.svg.length <= MAX_IMAGE_LENGTH) {
          sendToApp({ type: "reef:image", svg: msg.svg });
        } else {
          sendToApp({ type: "reef:failed", message: "This diagram is too large to download." });
        }
        return;
      }
      if (msg.type === "reef:inner:failed") {
        sendToApp({ type: "reef:failed", message: cleanMessage(msg.message) });
        return;
      }
      if (msg.type === "reef:inner:storage") {
        if (typeof msg.id !== "string" || msg.id.length === 0 || msg.id.length > MAX_ID_LENGTH) {
          return;
        }
        if (!currentDataEnabled) {
          replyStorageToInner(msg.id, false, undefined, "This artifact does not keep data.");
          return;
        }
        const validated = validateStorageCall(msg);
        if (!validated.ok) {
          replyStorageToInner(msg.id, false, undefined, validated.message);
          return;
        }
        storageQueue.enqueue(msg.id, validated.call);
      }
    }
  });

  sendToApp({ type: "reef:ready" });
}

if (typeof window !== "undefined" && typeof document !== "undefined") {
  startViewer();
}
