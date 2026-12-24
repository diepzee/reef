/**
 * Validation for `window.storage` calls inside the isolated artifact viewer.
 *
 * Enforces key/prefix/value shape and size rules before any message leaves the
 * viewer. Queuing, coalescing, and write serialization live in the app outside
 * the frame (`AppStorageQueue` in `src/artifactStorage.ts`) so theme changes
 * and leaving the page lose nothing.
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
