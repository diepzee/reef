/**
 * App-side storage bridges and per-artifact queue between `ArtifactFrame` and
 * Reef's data endpoints (Stage 5, RUG-210).
 *
 * Depends on no signed-in router or session globals so the public `/a` share
 * bundle can import `AppStorageQueue`, `createPublicLinkStorageBridge`, and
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

export interface StorageBridgeOptions {
  keepalive?: boolean;
}

export type StorageBridge = (
  call: StorageCallRequest,
  options?: StorageBridgeOptions,
) => Promise<StorageCallOutcome>;

export const MAX_STORAGE_KEY = 200;
export const MAX_STORAGE_VALUE_BYTES = 100_000;
export const MAX_QUEUE_WAITING = 200;
export const MAX_CONCURRENT_READS = 6;
/** Browsers refuse a `keepalive` request once all of them together pass 64 KiB. */
const KEEPALIVE_MAX_BYTES = 60_000;
let keepaliveBytes = 0;
/** After this long a call counts as failed, so that nothing waits for it forever. */
const CALL_TIMEOUT_MS = 30_000;
const VALID_OPS = new Set<string>(["get", "set", "delete", "list"]);
const BAD_KEY_CHARS = /[\s/\\'"]/;
const encoder = typeof TextEncoder !== "undefined" ? new TextEncoder() : null;

function byteLength(text: string): number {
  return encoder ? encoder.encode(text).byteLength : text.length;
}

function isWriteOp(op: StorageOp): boolean {
  return op === "set" || op === "delete";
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
      return {
        ok: false,
        message: "A prefix must be at most 200 characters without spaces, slashes, or quotes.",
      };
    }
    return { ok: true, call: { op: "list", prefix, shared } };
  }

  const key = msg.key;
  if (typeof key !== "string" || key.length === 0 || key.length > MAX_STORAGE_KEY || BAD_KEY_CHARS.test(key)) {
    return {
      ok: false,
      message: "A key must be 1 to 200 characters without spaces, slashes, or quotes.",
    };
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

interface QueueEntry {
  /** The bridge of the version that made the call: a later one may read it differently. */
  bridge: StorageBridge;
  call: StorageCallRequest;
  resolvers: Array<(outcome: StorageCallOutcome) => void>;
}

/**
 * Per-artifact storage queue kept in the app outside the iframe.
 *
 * - Writes (`set`, `delete`) run one at a time in strict FIFO order.
 * - Reads (`get`, `list`) between two writes run up to 6 concurrently.
 * - While a `set` waits in the queue, a newer `set` for the same `(shared, key)`
 *   replaces it (unless blocked by a waiting read/delete/list on that key) and
 *   all coalesced callers receive the newer answer.
 * - Caps waiting entries at 200 and refuses the 201st in words.
 * - Order holds across a new `show`: its reads wait behind earlier writes.
 * - `prepareErase(shared)` refuses new calls, drops waiting calls for that
 *   bucket, and waits for any currently running write to finish before `DELETE`.
 * - `flushForLeave()` sends the last waiting write of each key immediately with
 *   `keepalive: true` on `pagehide`.
 */
export class AppStorageQueue {
  private bridge: StorageBridge;
  private runningWrites = 0;
  private runningReads = 0;
  private paused = false;
  private waiting: QueueEntry[] = [];
  private runningWriteWaiters: Array<() => void> = [];

  constructor(bridge: StorageBridge) {
    this.bridge = bridge;
  }

  setBridge(bridge: StorageBridge): void {
    this.bridge = bridge;
  }

  enqueue(call: StorageCallRequest): Promise<StorageCallOutcome> {
    if (this.paused) {
      return Promise.resolve({ ok: false, message: "Saved data is being erased." });
    }
    const canStartNow =
      this.waiting.length === 0 &&
      (isWriteOp(call.op)
        ? this.runningWrites === 0 && this.runningReads === 0
        : this.runningWrites === 0 && this.runningReads < MAX_CONCURRENT_READS);

    if (!canStartNow && call.op === "set") {
      for (let i = this.waiting.length - 1; i >= 0; i -= 1) {
        const entry = this.waiting[i]!;
        if (entry.call.shared !== call.shared) continue;
        if (entry.call.op === "set" && entry.call.key === call.key) {
          entry.call = call;
          entry.bridge = this.bridge;
          return new Promise<StorageCallOutcome>((resolve) => {
            entry.resolvers.push(resolve);
          });
        }
        if (entry.call.op === "list" || entry.call.key === call.key) {
          break;
        }
      }
    }

    if (!canStartNow && this.waiting.length >= MAX_QUEUE_WAITING) {
      return Promise.resolve({
        ok: false,
        message: "Too many storage calls are already waiting. Try again in a moment.",
      });
    }

    return new Promise<StorageCallOutcome>((resolve) => {
      this.waiting.push({ bridge: this.bridge, call, resolvers: [resolve] });
      this.pump();
    });
  }

  /**
   * Pause the queue, drop waiting calls for the erased bucket, and wait for any
   * currently running write to finish on the server before issuing `DELETE`.
   */
  prepareErase(shared: boolean): Promise<void> {
    this.paused = true;
    const kept: QueueEntry[] = [];
    for (const entry of this.waiting) {
      if (entry.call.shared === shared) {
        for (const resolve of entry.resolvers) {
          resolve({ ok: false, message: "Saved data is being erased." });
        }
      } else {
        kept.push(entry);
      }
    }
    this.waiting = kept;
    if (this.runningWrites === 0) return Promise.resolve();
    return new Promise<void>((resolve) => {
      this.runningWriteWaiters.push(resolve);
    });
  }

  resumeAfterErase(): void {
    this.paused = false;
    this.pump();
  }

  /** On `pagehide`, send the last waiting write of each `(shared, key)` with `keepalive`. */
  flushForLeave(): void {
    const lastByKey = new Map<string, QueueEntry>();
    const remaining: QueueEntry[] = [];

    for (const entry of this.waiting) {
      if (isWriteOp(entry.call.op) && entry.call.key !== undefined) {
        const mapKey = `${entry.call.shared ? "1" : "0"}:${entry.call.key}`;
        const prev = lastByKey.get(mapKey);
        if (prev) {
          // Resolve superseded waiting writes cleanly if the page stays alive.
          for (const resolve of prev.resolvers) {
            resolve({ ok: false, message: "The page closed before this save finished." });
          }
        }
        lastByKey.set(mapKey, entry);
      } else {
        remaining.push(entry);
      }
    }

    this.waiting = remaining;
    for (const entry of lastByKey.values()) {
      let pending: Promise<StorageCallOutcome>;
      try {
        pending = Promise.resolve(entry.bridge(entry.call, { keepalive: true }));
      } catch {
        pending = Promise.resolve({
          ok: false,
          message: "Reef could not reach saved data right now.",
        });
      }
      void pending.then(
        (outcome) => {
          for (const resolve of entry.resolvers) resolve(outcome);
        },
        () => {
          for (const resolve of entry.resolvers) {
            resolve({ ok: false, message: "Reef could not reach saved data right now." });
          }
        },
      );
    }
    this.notifyWaiters();
  }

  private pump(): void {
    if (this.paused) {
      this.notifyWaiters();
      return;
    }

    while (this.waiting.length > 0) {
      const head = this.waiting[0]!;
      const write = isWriteOp(head.call.op);
      if (write) {
        if (this.runningWrites > 0 || this.runningReads > 0) break;
        this.waiting.shift();
        this.runningWrites += 1;
        this.runEntry(head, true);
        break;
      } else {
        if (this.runningWrites > 0 || this.runningReads >= MAX_CONCURRENT_READS) break;
        this.waiting.shift();
        this.runningReads += 1;
        this.runEntry(head, false);
      }
    }

    this.notifyWaiters();
  }

  private runEntry(entry: QueueEntry, write: boolean): void {
    let pending: Promise<StorageCallOutcome>;
    try {
      pending = Promise.resolve(entry.bridge(entry.call));
    } catch {
      pending = Promise.resolve({
        ok: false,
        message: "Reef could not reach saved data right now.",
      });
    }
    void pending
      .catch(
        (): StorageCallOutcome => ({
          ok: false,
          message: "Reef could not reach saved data right now.",
        }),
      )
      .then((outcome) => {
        if (write) this.runningWrites -= 1;
        else this.runningReads -= 1;
        for (const resolve of entry.resolvers) {
          resolve(outcome);
        }
        this.pump();
      });
  }

  private notifyWaiters(): void {
    if (this.runningWrites === 0 && this.runningWriteWaiters.length > 0) {
      const list = this.runningWriteWaiters.splice(0);
      for (const fn of list) fn();
    }
  }
}

const queues = new Map<string, AppStorageQueue>();

/**
 * The one queue of an artifact, kept while the app is open. A reader who leaves
 * the artifact and comes back reads behind the saves that still run, and a save
 * that still waits when the site closes is sent from any page.
 */
export function storageQueueFor(address: string): AppStorageQueue {
  let queue = queues.get(address);
  if (!queue) {
    const made = new AppStorageQueue(
      createRejectedStorageBridge("This artifact does not keep data."),
    );
    window.addEventListener("pagehide", () => made.flushForLeave());
    queues.set(address, made);
    queue = made;
  }
  return queue;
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
 * already under way when the reader leaves the page still arrives. Calls
 * `onOutOfDate` when the version, the data or the consent the page was loaded
 * with is no longer there.
 */
export function createApiStorageBridge({
  dataUrl,
  version,
  onOutOfDate,
}: {
  dataUrl: string;
  version: number;
  onOutOfDate?: () => void;
}): StorageBridge {
  return async (
    call: StorageCallRequest,
    options?: StorageBridgeOptions,
  ): Promise<StorageCallOutcome> => {
    const body = JSON.stringify({
      version,
      op: call.op,
      key: call.key ?? null,
      value: call.value ?? null,
      prefix: call.prefix ?? "",
      shared: call.shared,
    });
    const size = byteLength(body);
    const useKeepalive =
      (options?.keepalive === true || isWriteOp(call.op)) &&
      keepaliveBytes + size <= KEEPALIVE_MAX_BYTES;
    if (useKeepalive) keepaliveBytes += size;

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
        signal: AbortSignal.timeout(CALL_TIMEOUT_MS),
        ...(useKeepalive ? { keepalive: true } : {}),
      });
    } catch {
      return {
        ok: false,
        message: "Reef could not reach saved data right now. Check your connection and try again.",
      };
    } finally {
      if (useKeepalive) keepaliveBytes -= size;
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
    const detail =
      typeof payload.detail === "string" && payload.detail.trim() ? payload.detail.trim() : "";
    if (["version_conflict", "data_consent", "not_found"].includes(code)) {
      onOutOfDate?.();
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
 * Fetches `POST /api/shared/link/data` once on success and answers all shared
 * `get` and `list` calls from a `Map` (preserving keys such as `__proto__`).
 * Never caches failed responses so a later call retries. Refuses personal reads
 * and every write.
 */
export function createPublicLinkStorageBridge({
  token,
  version,
  onVersionConflict,
}: {
  token: string;
  version: number;
  onVersionConflict?: () => void;
}): StorageBridge {
  let cachedItems: Map<string, string> | null = null;
  let inFlight: Promise<
    { ok: true; items: Map<string, string> } | { ok: false; message: string }
  > | null = null;

  function loadItems() {
    if (cachedItems !== null) {
      return Promise.resolve({ ok: true as const, items: cachedItems });
    }
    if (!inFlight) {
      inFlight = fetch("/api/shared/link/data", {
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
          if (response.status === 409) {
            onVersionConflict?.();
            return {
              ok: false as const,
              message: "A newer version of this artifact was saved. Reload to view its saved data.",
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
          const items = new Map<string, string>();
          if (json && json.items && typeof json.items === "object") {
            for (const [k, v] of Object.entries(json.items)) {
              if (typeof v === "string") items.set(k, v);
            }
          }
          cachedItems = items;
          return { ok: true as const, items };
        })
        .catch(() => ({
          ok: false as const,
          message: "Reef could not load saved data right now. Check your connection and try again.",
        }))
        .finally(() => {
          inFlight = null;
        });
    }
    return inFlight;
  }

  return async (call: StorageCallRequest): Promise<StorageCallOutcome> => {
    if (isWriteOp(call.op)) {
      return { ok: false, message: "A public link cannot change saved data." };
    }
    if (!call.shared) {
      return { ok: false, message: "Saved personal data is not available on a public link." };
    }

    const snapshot = await loadItems();
    if (!snapshot.ok) return snapshot;

    if (call.op === "get") {
      const key = call.key ?? "";
      if (snapshot.items.has(key)) {
        return { ok: true, result: { key, value: snapshot.items.get(key)!, shared: true } };
      }
      return { ok: true, result: null };
    }

    const prefix = call.prefix ?? "";
    const keys = Array.from(snapshot.items.keys())
      .filter((k) => k.startsWith(prefix))
      .sort();
    return { ok: true, result: { keys, prefix, shared: true } };
  };
}
