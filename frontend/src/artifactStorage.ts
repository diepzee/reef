/**
 * App-side storage bridges between `ArtifactFrame` and Reef's data endpoints
 * (Stage 5, RUG-210).
 *
 * Depends on no signed-in router or session globals so the public `/a` share
 * bundle can import `createPublicLinkStorageBridge` and
 * `createRejectedStorageBridge` cleanly without pulling in app code.
 */

export type StorageOp = "get" | "set" | "delete" | "list";

export interface StorageCallRequest {
  op: StorageOp;
  key?: string;
  value?: string;
  prefix?: string;
  shared: boolean;
}

export type StorageCallOutcome =
  | { ok: true; result: unknown }
  | { ok: false; message: string };

export type StorageBridge = (call: StorageCallRequest) => Promise<StorageCallOutcome>;

export const MAX_STORAGE_KEY = 200;
export const MAX_STORAGE_VALUE_BYTES = 100_000;
const KEEPALIVE_MAX_BYTES = 60_000;
const VALID_OPS = new Set<string>(["get", "set", "delete", "list"]);
const BAD_KEY_CHARS = /[\s/\\'"]/;
const encoder = typeof TextEncoder !== "undefined" ? new TextEncoder() : null;

function byteLength(text: string): number {
  return encoder ? encoder.encode(text).byteLength : text.length;
}

/** Defense-in-depth validation in the app before any viewer message hits an API. */
export function validateAppStorageCall(
  msg: Record<string, unknown>,
): { ok: true; call: StorageCallRequest } | { ok: false; message: string } {
  const op = msg.op;
  if (typeof op !== "string" || !VALID_OPS.has(op)) {
    return { ok: false, message: "Unknown storage operation." };
  }
  if (typeof msg.shared !== "boolean") {
    return { ok: false, message: "The shared flag must be true or false." };
  }
  const shared = msg.shared;

  if (op === "list") {
    const prefix = msg.prefix === undefined || msg.prefix === null ? "" : msg.prefix;
    if (typeof prefix !== "string" || prefix.length > MAX_STORAGE_KEY || BAD_KEY_CHARS.test(prefix)) {
      return { ok: false, message: "A prefix must be at most 200 characters without spaces, slashes, or quotes." };
    }
    return { ok: true, call: { op: "list", prefix, shared } };
  }

  const key = msg.key;
  if (typeof key !== "string" || key.length === 0 || key.length > MAX_STORAGE_KEY || BAD_KEY_CHARS.test(key)) {
    return { ok: false, message: "A key must be 1 to 200 characters without spaces, slashes, or quotes." };
  }

  if (op === "set") {
    if (typeof msg.value !== "string") {
      return { ok: false, message: "A saved value must be text." };
    }
    if (byteLength(msg.value) > MAX_STORAGE_VALUE_BYTES) {
      return { ok: false, message: "This value is too large to save (maximum 100,000 bytes)." };
    }
    return { ok: true, call: { op: "set", key, value: msg.value, shared } };
  }

  return { ok: true, call: { op: op as "get" | "delete", key, shared } };
}

function fallbackErrorMessage(status: number, code: string): string {
  if (code === "data_consent") return "Allow this artifact to save data first.";
  if (code === "data_read_only") return "You can read shared data here, not change it.";
  if (code === "data_key") return "That key cannot be used.";
  if (code === "data_value") return "That value cannot be saved.";
  if (code === "data_full") return "This artifact has reached its saved data limit.";
  if (code === "rate_limited" || status === 429) {
    return "Too many data requests right now. Try again in a moment.";
  }
  if (code === "version_conflict" || status === 409) {
    return "A newer version of this artifact was saved. Reload to keep saving.";
  }
  if (status === 404) return "This artifact is no longer available.";
  return "Reef could not reach saved data right now. Try again in a moment.";
}

/**
 * Signed-in storage bridge calling `POST /api/artifacts/<space>/<id>/data` or
 * `POST /api/shared/<share_id>/data` with the CSRF header.
 *
 * Uses `keepalive: true` on `set`/`delete` payloads under 60 KB so a save
 * already under way when the reader leaves the page still arrives.
 */
export function createApiStorageBridge({
  dataUrl,
  version,
  onVersionConflict,
}: {
  dataUrl: string;
  version: number;
  onVersionConflict?: () => void;
}): StorageBridge {
  return async (call: StorageCallRequest): Promise<StorageCallOutcome> => {
    const body = JSON.stringify({
      version,
      op: call.op,
      key: call.key ?? null,
      value: call.value ?? null,
      prefix: call.prefix ?? "",
      shared: call.shared,
    });
    const isWrite = call.op === "set" || call.op === "delete";
    const useKeepalive = isWrite && byteLength(body) <= KEEPALIVE_MAX_BYTES;

    let response: Response;
    try {
      response = await fetch(dataUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-Reef-Csrf": "1",
        },
        body,
        ...(useKeepalive ? { keepalive: true } : {}),
      });
    } catch {
      return { ok: false, message: "Reef could not reach saved data right now. Check your connection and try again." };
    }

    let payload: Record<string, unknown> = {};
    try {
      const parsed = await response.json();
      if (parsed && typeof parsed === "object") payload = parsed as Record<string, unknown>;
    } catch {
      // Non-JSON error body; fall back to status wording.
    }

    if (response.ok) {
      return { ok: true, result: "result" in payload ? payload.result : null };
    }

    const code = typeof payload.error === "string" ? payload.error : "";
    const detail = typeof payload.detail === "string" && payload.detail.trim() ? payload.detail.trim() : "";
    if (response.status === 409 || code === "version_conflict") {
      onVersionConflict?.();
    }
    return {
      ok: false,
      message: detail || fallbackErrorMessage(response.status, code),
    };
  };
}

/** Local bridge that refuses every call without making a network request. */
export function createRejectedStorageBridge(reason: string): StorageBridge {
  return async () => ({ ok: false, message: reason });
}

/**
 * Read-only storage bridge for a public `/a#<token>` link with `shows_data`.
 *
 * Fetches `POST /api/shared/link/data` once and answers all shared `get` and
 * `list` calls from that copy. Refuses personal reads and every write.
 */
export function createPublicLinkStorageBridge({
  token,
  version,
}: {
  token: string;
  version: number;
}): StorageBridge {
  let loaded: Promise<{ ok: true; items: Record<string, string> } | { ok: false; message: string }> | null =
    null;

  function loadOnce() {
    if (!loaded) {
      loaded = fetch("/api/shared/link/data", {
        method: "POST",
        credentials: "omit",
        referrerPolicy: "no-referrer",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, version }),
      })
        .then(async (response) => {
          if (response.status === 429) {
            return {
              ok: false as const,
              message: "Many people are opening shared data right now. Try again in a minute.",
            };
          }
          if (!response.ok) {
            return {
              ok: false as const,
              message:
                response.status >= 500
                  ? "Reef could not load saved data right now. Try again in a moment."
                  : "Saved data is not available for this link.",
            };
          }
          const json = (await response.json()) as { items?: Record<string, unknown> };
          const items: Record<string, string> = {};
          if (json && json.items && typeof json.items === "object") {
            for (const [k, v] of Object.entries(json.items)) {
              if (typeof v === "string") items[k] = v;
            }
          }
          return { ok: true as const, items };
        })
        .catch(() => ({
          ok: false as const,
          message: "Reef could not load saved data right now. Check your connection and try again.",
        }));
    }
    return loaded;
  }

  return async (call: StorageCallRequest): Promise<StorageCallOutcome> => {
    if (call.op === "set" || call.op === "delete") {
      return { ok: false, message: "A public link cannot change saved data." };
    }
    if (!call.shared) {
      return { ok: false, message: "Saved personal data is not available on a public link." };
    }

    const snapshot = await loadOnce();
    if (!snapshot.ok) return snapshot;

    if (call.op === "get") {
      const key = call.key ?? "";
      if (Object.prototype.hasOwnProperty.call(snapshot.items, key)) {
        return { ok: true, result: { key, value: snapshot.items[key]!, shared: true } };
      }
      return { ok: true, result: null };
    }

    const prefix = call.prefix ?? "";
    const keys = Object.keys(snapshot.items)
      .filter((k) => k.startsWith(prefix))
      .sort();
    return { ok: true, result: { keys, prefix, shared: true } };
  };
}
