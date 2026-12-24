/** Unit tests for viewer-side `window.storage` call validation. */

import { describe, expect, test } from "bun:test";

import { validateStorageCall } from "./storage";

describe("validateStorageCall", () => {
  test("accepts valid get, set, delete, and list payloads", () => {
    expect(validateStorageCall({ op: "get", key: "notes:1", shared: false })).toEqual({
      ok: true,
      call: { op: "get", key: "notes:1", shared: false },
    });
    expect(validateStorageCall({ op: "set", key: "__proto__", value: "v", shared: true })).toEqual({
      ok: true,
      call: { op: "set", key: "__proto__", value: "v", shared: true },
    });
    expect(validateStorageCall({ op: "delete", key: "a-b_c", shared: false })).toEqual({
      ok: true,
      call: { op: "delete", key: "a-b_c", shared: false },
    });
    expect(validateStorageCall({ op: "list", prefix: "", shared: true })).toEqual({
      ok: true,
      call: { op: "list", prefix: "", shared: true },
    });
  });

  test("rejects bad ops, keys, prefixes, values, and non-boolean shared", () => {
    expect(validateStorageCall({ op: "drop", key: "a", shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "get", key: "", shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "get", key: "a b", shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "get", key: "a/b", shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "get", key: "a\\b", shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "get", key: "a'b", shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "get", key: 'a"b', shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "get", key: "x".repeat(201), shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "list", prefix: "a b", shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "set", key: "a", value: 42, shared: false }).ok).toBe(false);
    expect(
      validateStorageCall({ op: "set", key: "a", value: "€".repeat(33_334), shared: false }).ok,
    ).toBe(false);
    expect(validateStorageCall({ op: "get", key: "a", shared: "false" }).ok).toBe(false);
  });
});
