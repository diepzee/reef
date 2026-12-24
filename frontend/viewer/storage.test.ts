/**
 * Unit tests for viewer storage validation and queuing (`viewer/storage.ts`):
 * key/prefix/value limits, 20-waiting cap, same-key `set` coalescing with
 * ordering preservation, and stale `show` dropping.
 */

import { describe, expect, test } from "bun:test";

import {
  MAX_STORAGE_KEY,
  MAX_STORAGE_PENDING,
  MAX_STORAGE_VALUE_BYTES,
  StorageQueue,
  validateStorageCall,
} from "./storage";

describe("validateStorageCall", () => {
  test("accepts valid get, set, delete, and list payloads", () => {
    expect(validateStorageCall({ op: "get", key: "theme:1", shared: false })).toEqual({
      ok: true,
      call: { op: "get", key: "theme:1", shared: false },
    });
    expect(validateStorageCall({ op: "set", key: "note", value: "hello", shared: true })).toEqual({
      ok: true,
      call: { op: "set", key: "note", value: "hello", shared: true },
    });
    expect(validateStorageCall({ op: "delete", key: "note", shared: false })).toEqual({
      ok: true,
      call: { op: "delete", key: "note", shared: false },
    });
    expect(validateStorageCall({ op: "list", prefix: "item_", shared: true })).toEqual({
      ok: true,
      call: { op: "list", prefix: "item_", shared: true },
    });
    expect(validateStorageCall({ op: "list", prefix: "", shared: false })).toEqual({
      ok: true,
      call: { op: "list", prefix: "", shared: false },
    });
  });

  test("rejects bad ops, keys, prefixes, values, and non-boolean shared", () => {
    expect(validateStorageCall({ op: "eval", key: "a", shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "get", key: "", shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "get", key: "has space", shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "get", key: "a/b", shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "get", key: "a\\b", shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "get", key: 'a"b', shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "get", key: "a'b", shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "get", key: "k".repeat(MAX_STORAGE_KEY + 1), shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "list", prefix: "bad/prefix", shared: false }).ok).toBe(false);
    expect(validateStorageCall({ op: "set", key: "a", value: 123, shared: false }).ok).toBe(false);
    expect(
      validateStorageCall({
        op: "set",
        key: "a",
        value: "x".repeat(MAX_STORAGE_VALUE_BYTES + 1),
        shared: false,
      }).ok,
    ).toBe(false);
    expect(validateStorageCall({ op: "get", key: "a", shared: "yes" }).ok).toBe(false);
  });
});

describe("StorageQueue", () => {
  test("serializes calls in order and coalesces waiting sets for the same key", () => {
    const dispatched: Array<{ show: number; id: string; op: string; key?: string; value?: string }> = [];
    const replied: Array<{ id: string; ok: boolean; result?: unknown; message?: string }> = [];
    const queue = new StorageQueue(
      (show, id, call) => {
        dispatched.push({ show, id, op: call.op, key: call.key, value: call.value });
      },
      (id, ok, result, message) => {
        replied.push({ id, ok, result, message });
      },
    );

    queue.reset(1);
    // Call 1 dispatches immediately (in-flight).
    queue.enqueue("c1", { op: "set", key: "note", value: "a", shared: false });
    // Calls 2, 3, 4 wait while c1 is in flight and coalesce into ONE waiting set ("abc").
    queue.enqueue("c2", { op: "set", key: "note", value: "ab", shared: false });
    queue.enqueue("c3", { op: "set", key: "note", value: "abc", shared: false });
    // An intervening get is NOT coalesced past; a later set stays after the get.
    queue.enqueue("c4", { op: "get", key: "note", shared: false });
    queue.enqueue("c5", { op: "set", key: "note", value: "abcd", shared: false });

    expect(dispatched.length).toBe(1);
    expect(dispatched[0]).toEqual({ show: 1, id: "c1", op: "set", key: "note", value: "a" });

    // Complete c1 -> dispatches coalesced c2/c3 with value "abc".
    queue.complete(1, "c1", true, { key: "note", value: "a", shared: false });
    expect(dispatched[1]).toEqual({ show: 1, id: "c2", op: "set", key: "note", value: "abc" });

    // Completing c2 resolves BOTH c2 and c3 with the newer value, then dispatches c4 (get).
    queue.complete(1, "c2", true, { key: "note", value: "abc", shared: false });
    expect(replied).toEqual([
      { id: "c1", ok: true, result: { key: "note", value: "a", shared: false }, message: undefined },
      { id: "c2", ok: true, result: { key: "note", value: "abc", shared: false }, message: undefined },
      { id: "c3", ok: true, result: { key: "note", value: "abc", shared: false }, message: undefined },
    ]);
    expect(dispatched[2]).toEqual({ show: 1, id: "c4", op: "get", key: "note", value: undefined });

    // Stale show answer is ignored.
    queue.complete(0, "c4", true, { key: "note", value: "stale", shared: false });
    expect(replied.length).toBe(3);

    // Complete c4 -> dispatches c5.
    queue.complete(1, "c4", true, { key: "note", value: "abc", shared: false });
    expect(dispatched[3]).toEqual({ show: 1, id: "c5", op: "set", key: "note", value: "abcd" });
  });

  test("caps waiting calls at 20 and refuses the 21st in words without dropping earlier ones", () => {
    const dispatched: string[] = [];
    const replied: Array<{ id: string; ok: boolean; message?: string }> = [];
    const queue = new StorageQueue(
      (_show, id) => dispatched.push(id),
      (id, ok, _res, message) => replied.push({ id, ok, message }),
    );

    queue.reset(2);
    // 1 in-flight + 20 waiting (distinct keys so none coalesce) = allowed.
    for (let i = 0; i <= MAX_STORAGE_PENDING; i += 1) {
      queue.enqueue(`id-${i}`, { op: "get", key: `k${i}`, shared: false });
    }
    expect(dispatched).toEqual(["id-0"]);
    expect(replied).toEqual([]);

    // Next distinct call exceeds 20 waiting and is immediately refused in words.
    queue.enqueue("overflow", { op: "get", key: "k-extra", shared: false });
    expect(replied.length).toBe(1);
    expect(replied[0]!.id).toBe("overflow");
    expect(replied[0]!.ok).toBe(false);
    expect(replied[0]!.message).toContain("Too many");
  });
});
