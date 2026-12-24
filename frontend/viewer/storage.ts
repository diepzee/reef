/**
 * Validation and per-show serialized queuing for `window.storage` calls inside
 * the isolated artifact viewer.
 *
 * Enforces key/prefix/value shape and size rules before any message leaves the
 * viewer, caps waiting calls at 20, and coalesces consecutive waiting `set`
 * calls on the same `(shared, key)` so saving on every keystroke never fills
 * the queue while still preserving strict causal order.
 */

export type StorageOp = "get" | "set" | "delete" | "list";

export interface ValidStorageCall {
  op: StorageOp;
  key?: string;
  value?: string;
  prefix?: string;
  shared: boolean;
}

export const MAX_STORAGE_KEY = 200;
export const MAX_STORAGE_VALUE_BYTES = 100_000;
export const MAX_STORAGE_PENDING = 20;

const VALID_OPS = new Set<string>(["get", "set", "delete", "list"]);
const BAD_KEY_CHARS = /[\s/\\'"]/;
const encoder = typeof TextEncoder !== "undefined" ? new TextEncoder() : null;

export function utf8ByteLength(value: string): number {
  if (encoder) return encoder.encode(value).byteLength;
  return value.length;
}

export function validateStorageKey(key: unknown): string | null {
  if (typeof key !== "string" || key.length === 0 || key.length > MAX_STORAGE_KEY) {
    return "A key must be 1 to 200 characters.";
  }
  if (BAD_KEY_CHARS.test(key)) {
    return "A key cannot contain spaces, slashes, or quotes.";
  }
  return null;
}

export function validateStoragePrefix(prefix: unknown): string | null {
  if (typeof prefix !== "string" || prefix.length > MAX_STORAGE_KEY) {
    return "A prefix must be at most 200 characters.";
  }
  if (BAD_KEY_CHARS.test(prefix)) {
    return "A prefix cannot contain spaces, slashes, or quotes.";
  }
  return null;
}

export function validateStorageValue(value: unknown): string | null {
  if (typeof value !== "string") {
    return "A saved value must be text.";
  }
  if (utf8ByteLength(value) > MAX_STORAGE_VALUE_BYTES) {
    return "This value is too large to save (maximum 100,000 bytes).";
  }
  return null;
}

export function validateStorageCall(
  msg: Record<string, unknown>,
): { ok: true; call: ValidStorageCall } | { ok: false; message: string } {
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
    const prefixErr = validateStoragePrefix(prefix);
    if (prefixErr) return { ok: false, message: prefixErr };
    return { ok: true, call: { op: "list", prefix: prefix as string, shared } };
  }

  const keyErr = validateStorageKey(msg.key);
  if (keyErr) return { ok: false, message: keyErr };
  const key = msg.key as string;

  if (op === "set") {
    const valErr = validateStorageValue(msg.value);
    if (valErr) return { ok: false, message: valErr };
    return { ok: true, call: { op: "set", key, value: msg.value as string, shared } };
  }

  return { ok: true, call: { op: op as "get" | "delete", key, shared } };
}

interface QueueEntry {
  dispatchId: string;
  waiterIds: string[];
  call: ValidStorageCall;
}

export class StorageQueue {
  private show = 0;
  private inFlight: QueueEntry | null = null;
  private waiting: QueueEntry[] = [];

  constructor(
    private readonly dispatch: (show: number, id: string, call: ValidStorageCall) => void,
    private readonly reply: (id: string, ok: boolean, result?: unknown, message?: string) => void,
  ) {}

  reset(nextShow: number): void {
    this.show = nextShow;
    this.inFlight = null;
    this.waiting = [];
  }

  enqueue(waiterId: string, call: ValidStorageCall): void {
    if (this.inFlight === null) {
      const entry: QueueEntry = { dispatchId: waiterId, waiterIds: [waiterId], call };
      this.inFlight = entry;
      this.dispatch(this.show, entry.dispatchId, entry.call);
      return;
    }

    // While a `set` waits in the queue, a newer `set` for the same `(shared, key)`
    // replaces it as long as no later read/delete/list depends on the earlier value.
    if (call.op === "set") {
      for (let i = this.waiting.length - 1; i >= 0; i -= 1) {
        const entry = this.waiting[i]!;
        if (entry.call.shared !== call.shared) continue;
        if (entry.call.op === "set" && entry.call.key === call.key) {
          entry.call = call;
          entry.waiterIds.push(waiterId);
          return;
        }
        // An intervening list or same-key get/delete blocks coalescing past it.
        if (entry.call.op === "list" || entry.call.key === call.key) {
          break;
        }
      }
    }

    if (this.waiting.length >= MAX_STORAGE_PENDING) {
      this.reply(
        waiterId,
        false,
        undefined,
        "Too many storage calls are already waiting. Try again in a moment.",
      );
      return;
    }

    this.waiting.push({ dispatchId: waiterId, waiterIds: [waiterId], call });
  }

  complete(show: number, dispatchId: string, ok: boolean, result?: unknown, message?: string): void {
    if (show !== this.show) return;
    if (!this.inFlight || this.inFlight.dispatchId !== dispatchId) return;
    const finished = this.inFlight;
    this.inFlight = null;

    for (const id of finished.waiterIds) {
      this.reply(id, ok, result, message);
    }

    if (this.waiting.length > 0) {
      const next = this.waiting.shift()!;
      this.inFlight = next;
      this.dispatch(this.show, next.dispatchId, next.call);
    }
  }
}
