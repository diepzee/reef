/**
 * Unit tests for app-side storage bridges (`src/artifactStorage.ts`):
 * signed-in API bridge (CSRF, keepalive, every error code), rejected bridge,
 * and public link one-shot read-only bridge.
 */

import { afterEach, beforeEach, describe, expect, test } from "bun:test";

import {
  AppStorageQueue,
  createApiStorageBridge,
  createPublicLinkStorageBridge,
  createRejectedStorageBridge,
  storageQueueFor,
  type StorageCallOutcome,
  type StorageCallRequest,
} from "./artifactStorage";

const realFetch = globalThis.fetch;
let calls: Array<{ url: string; init?: RequestInit }> = [];
let nextResponse: () => Response = () => new Response(null, { status: 500 });

beforeEach(() => {
  calls = [];
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(input), init });
    return nextResponse();
  }) as typeof fetch;
});

afterEach(() => {
  globalThis.fetch = realFetch;
});

describe("createApiStorageBridge", () => {
  test("sends CSRF header, version, op, and keepalive for writes, and maps every refusal cleanly", async () => {
    let changes = 0;
    const bridge = createApiStorageBridge({
      dataUrl: "/api/artifacts/personal/a1/data",
      version: 3,
      onOutOfDate: () => {
        changes += 1;
      },
    });

    nextResponse = () =>
      new Response(JSON.stringify({ result: { key: "k", value: "v", shared: false } }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    const setRes = await bridge({ op: "set", key: "k", value: "v", shared: false });
    expect(setRes).toEqual({ ok: true, result: { key: "k", value: "v", shared: false } });
    expect(calls[0]!.url).toBe("/api/artifacts/personal/a1/data");
    expect(calls[0]!.init?.method).toBe("POST");
    expect(calls[0]!.init?.keepalive).toBe(true);
    expect((calls[0]!.init?.headers as Record<string, string>)["X-Reef-Csrf"]).toBe("1");
    expect(JSON.parse(String(calls[0]!.init?.body))).toEqual({
      version: 3,
      op: "set",
      key: "k",
      value: "v",
      prefix: "",
      shared: false,
    });

    // 409 version_conflict triggers callback and returns server detail.
    nextResponse = () =>
      new Response(
        JSON.stringify({ error: "version_conflict", detail: "A newer version is active." }),
        { status: 409, headers: { "Content-Type": "application/json" } },
      );
    const conflictRes = await bridge({ op: "get", key: "k", shared: false });
    expect(conflictRes).toEqual({ ok: false, message: "A newer version is active." });
    expect(changes).toBe(1);

    // Every other server error code passes its detail message through.
    for (const [status, error, detail] of [
      [403, "data_consent", "Allow this version before saving."],
      [403, "data_read_only", "You can read shared data, not change it."],
      [400, "data_full", "This artifact is full."],
      [429, "rate_limited", "Too many saves right now."],
      [404, "not_found", "This artifact is no longer available."],
    ] as const) {
      nextResponse = () =>
        new Response(JSON.stringify({ error, detail }), {
          status,
          headers: { "Content-Type": "application/json" },
        });
      changes = 0;
      const res = await bridge({ op: "delete", key: "k", shared: true });
      expect(res).toEqual({ ok: false, message: detail });
      // Consent or saved data that is gone means that the page is out of date.
      expect(changes).toBe(error === "data_consent" || error === "not_found" ? 1 : 0);
    }
  });
});

test("saves under way together never ask for more keepalive than a browser allows", async () => {
  const waiting: Array<(response: Response) => void> = [];
  globalThis.fetch = ((input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(input), init });
    return new Promise<Response>((resolve) => waiting.push(resolve));
  }) as typeof fetch;
  const bridge = createApiStorageBridge({ dataUrl: "/data", version: 1 });
  const save = (key: string, size: number) =>
    bridge({ op: "set", key, value: "x".repeat(size), shared: false });
  const all = [save("a", 50_000), save("b", 20_000), save("c", 5_000)];
  expect(calls.map((call) => call.init?.keepalive === true)).toEqual([true, false, true]);
  for (const finish of waiting) finish(new Response('{"result":null}'));
  await Promise.all(all);
  // Finished saves give their room back.
  const last = save("d", 50_000);
  expect(calls[3]!.init?.keepalive).toBe(true);
  waiting[3]!(new Response('{"result":null}'));
  await last;
});

test("an artifact that is opened again gets the queue whose saves still run", () => {
  const first = storageQueueFor("/api/artifacts/personal/q1");
  expect(storageQueueFor("/api/artifacts/personal/q1")).toBe(first);
  expect(storageQueueFor("/api/artifacts/personal/q2")).not.toBe(first);
});

describe("createPublicLinkStorageBridge", () => {
  test("fetches /api/shared/link/data once, serves shared get/list from memory, and refuses personal/writes", async () => {
    nextResponse = () =>
      new Response(
        JSON.stringify({ items: { "item:b": "2", "item:a": "1", other: "x" } }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );

    const bridge = createPublicLinkStorageBridge({ token: "tok_secret_123", version: 2 });

    expect(await bridge({ op: "get", key: "item:a", shared: true })).toEqual({
      ok: true,
      result: { key: "item:a", value: "1", shared: true },
    });
    expect(await bridge({ op: "get", key: "missing", shared: true })).toEqual({
      ok: true,
      result: null,
    });
    expect(await bridge({ op: "list", prefix: "item:", shared: true })).toEqual({
      ok: true,
      result: { keys: ["item:a", "item:b"], prefix: "item:", shared: true },
    });
    // Only ONE network request was made for all three reads!
    expect(calls.length).toBe(1);
    expect(calls[0]!.url).toBe("/api/shared/link/data");
    expect(calls[0]!.init?.credentials).toBe("omit");
    expect(calls[0]!.init?.referrerPolicy).toBe("no-referrer");
    expect(JSON.parse(String(calls[0]!.init?.body))).toEqual({
      token: "tok_secret_123",
      version: 2,
    });

    // Personal reads and any writes reject with plain words without extra network calls.
    const own = await bridge({ op: "get", key: "item:a", shared: false });
    expect(own.ok).toBe(false);
    const write = await bridge({ op: "set", key: "item:a", value: "9", shared: true });
    expect(write.ok).toBe(false);
    const del = await bridge({ op: "delete", key: "item:a", shared: true });
    expect(del.ok).toBe(false);
    expect(calls.length).toBe(1);
  });

  test("does not cache failed fetches, handles 409 with reload callback, and preserves __proto__ key", async () => {
    let conflicts = 0;
    const bridge = createPublicLinkStorageBridge({
      token: "tok_retry",
      version: 1,
      onVersionConflict: () => {
        conflicts += 1;
      },
    });

    // 1. Transient failure is NOT cached; a later call tries again.
    nextResponse = () => new Response(null, { status: 503 });
    const first = await bridge({ op: "get", key: "__proto__", shared: true });
    expect(first.ok).toBe(false);
    expect(calls.length).toBe(1);

    // 2. 409 version_conflict triggers callback, says to reload, and is NOT cached.
    nextResponse = () =>
      new Response(JSON.stringify({ error: "version_conflict" }), {
        status: 409,
        headers: { "Content-Type": "application/json" },
      });
    const conflictRes = await bridge({ op: "get", key: "__proto__", shared: true });
    expect(conflictRes.ok).toBe(false);
    if (!conflictRes.ok) expect(conflictRes.message).toMatch(/newer version.*reload/i);
    expect(conflicts).toBe(1);
    expect(calls.length).toBe(2);

    // 3. Subsequent success caches and preserves a key literally named "__proto__".
    nextResponse = () =>
      new Response('{"items":{"__proto__":"kept","normal":"ok"}}', {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    expect(await bridge({ op: "get", key: "__proto__", shared: true })).toEqual({
      ok: true,
      result: { key: "__proto__", value: "kept", shared: true },
    });
    expect(await bridge({ op: "list", prefix: "", shared: true })).toEqual({
      ok: true,
      result: { keys: ["__proto__", "normal"], prefix: "", shared: true },
    });
    expect(calls.length).toBe(3);
  });
});

describe("AppStorageQueue", () => {
  test("serializes writes in order, coalesces waiting sets, runs up to 6 reads concurrently, and caps waiting at 200", async () => {
    const started: Array<{ call: StorageCallRequest; resolve: (o: StorageCallOutcome) => void }> = [];
    const queue = new AppStorageQueue((call) => {
      return new Promise<StorageCallOutcome>((resolve) => {
        started.push({ call, resolve });
      });
    });

    // 1. Slow write "a", then "ab", then "abc" while first is in flight:
    // "ab" and "abc" coalesce into one waiting write, neither runs until "a" finishes.
    const p1 = queue.enqueue({ op: "set", key: "note", value: "a", shared: false });
    const p2 = queue.enqueue({ op: "set", key: "note", value: "ab", shared: false });
    const p3 = queue.enqueue({ op: "set", key: "note", value: "abc", shared: false });
    expect(started.length).toBe(1);
    expect(started[0]!.call.value).toBe("a");

    started[0]!.resolve({ ok: true, result: { key: "note", value: "a", shared: false } });
    expect(await p1).toEqual({ ok: true, result: { key: "note", value: "a", shared: false } });
    await Promise.resolve();
    expect(started.length).toBe(2);
    expect(started[1]!.call.value).toBe("abc");

    started[1]!.resolve({ ok: true, result: { key: "note", value: "abc", shared: false } });
    expect(await p2).toEqual({ ok: true, result: { key: "note", value: "abc", shared: false } });
    expect(await p3).toEqual({ ok: true, result: { key: "note", value: "abc", shared: false } });

    // 2. Up to 6 reads run concurrently; a 7th waits, and a write waits until all reads finish.
    const readPromises = [];
    for (let i = 0; i < 7; i += 1) {
      readPromises.push(queue.enqueue({ op: "get", key: `r${i}`, shared: false }));
    }
    const writeAfterReads = queue.enqueue({ op: "set", key: "w", value: "1", shared: false });
    expect(started.length).toBe(2 + 6); // 6 reads started at once

    for (let i = 2; i < 8; i += 1) {
      started[i]!.resolve({ ok: true, result: null });
    }
    await Promise.resolve();
    await Promise.resolve();
    // 7th read starts next, write still waits for 7th read.
    expect(started.length).toBe(2 + 7);
    expect(started[8]!.call.op).toBe("get");
    started[8]!.resolve({ ok: true, result: null });
    await Promise.all(readPromises);
    await Promise.resolve();
    expect(started.length).toBe(2 + 8);
    expect(started[9]!.call.op).toBe("set");

    // 3. While write w is running, 200 distinct calls can wait; the 201st is refused in words.
    const waiting = [];
    for (let i = 0; i < 200; i += 1) {
      waiting.push(queue.enqueue({ op: "get", key: `k${i}`, shared: false }));
    }
    const overflow = await queue.enqueue({ op: "get", key: "k200", shared: false });
    expect(overflow.ok).toBe(false);
    if (!overflow.ok) expect(overflow.message).toMatch(/too many/i);

    started[9]!.resolve({ ok: true, result: { key: "w", value: "1", shared: false } });
    await writeAfterReads;
  });

  test("flushForLeave sends the last waiting write of each key with keepalive, and prepareErase drops waiting writes and waits for running ones", async () => {
    const started: Array<{
      call: StorageCallRequest;
      keepalive?: boolean;
      resolve: (o: StorageCallOutcome) => void;
    }> = [];
    const queue = new AppStorageQueue((call, opts) => {
      return new Promise<StorageCallOutcome>((resolve) => {
        started.push({ call, keepalive: opts?.keepalive, resolve });
      });
    });

    // Write 1 running, writes to note and title waiting.
    void queue.enqueue({ op: "set", key: "note", value: "a", shared: false });
    void queue.enqueue({ op: "set", key: "note", value: "ab", shared: false });
    void queue.enqueue({ op: "set", key: "__proto__", value: "p1", shared: true });
    expect(started.length).toBe(1);

    // flushForLeave immediately dispatches the last waiting write per (shared, key) with keepalive.
    queue.flushForLeave();
    expect(started.length).toBe(3);
    expect(started[1]!.call).toEqual({ op: "set", key: "note", value: "ab", shared: false });
    expect(started[1]!.keepalive).toBe(true);
    expect(started[2]!.call).toEqual({ op: "set", key: "__proto__", value: "p1", shared: true });
    expect(started[2]!.keepalive).toBe(true);

    for (const s of started) s.resolve({ ok: true, result: null });
    await Promise.resolve();

    // prepareErase waits for running writes and drops waiting writes for that bucket.
    const wRun = queue.enqueue({ op: "set", key: "k", value: "old", shared: false });
    const wWait = queue.enqueue({ op: "set", key: "k2", value: "drop-me", shared: false });
    let eraseReady = false;
    const eraseWait = queue.prepareErase(false).then(() => {
      eraseReady = true;
    });
    await Promise.resolve();
    expect(eraseReady).toBe(false);
    expect((await wWait).ok).toBe(false);

    started[started.length - 1]!.resolve({ ok: true, result: null });
    await wRun;
    await eraseWait;
    expect(eraseReady).toBe(true);
  });
});

describe("AppStorageQueue across versions and erasing", () => {
  test("a waiting save goes out under the version it was made for", async () => {
    const sent: string[] = [];
    let finishFirst: (o: StorageCallOutcome) => void = () => {};
    const bridgeFor = (version: string) => (call: StorageCallRequest) => {
      sent.push(`${version}:${call.value}`);
      return new Promise<StorageCallOutcome>((resolve) => {
        if (sent.length === 1) finishFirst = resolve;
        else resolve({ ok: true, result: null });
      });
    };
    const queue = new AppStorageQueue(bridgeFor("v1"));
    void queue.enqueue({ op: "set", key: "a", value: "1", shared: false });
    const waiting = queue.enqueue({ op: "set", key: "b", value: "2", shared: false });
    queue.setBridge(bridgeFor("v2"));
    finishFirst({ ok: true, result: null });
    await waiting;
    expect(sent).toEqual(["v1:1", "v1:2"]);
  });

  test("a call that arrives while erasing is refused and never runs afterwards", async () => {
    const sent: StorageCallRequest[] = [];
    const queue = new AppStorageQueue(async (call) => {
      sent.push(call);
      return { ok: true, result: null };
    });
    await queue.prepareErase(false);
    const late = queue.enqueue({ op: "set", key: "a", value: "back again", shared: false });
    queue.resumeAfterErase();
    expect((await late).ok).toBe(false);
    expect(sent).toEqual([]);
  });
});

describe("createRejectedStorageBridge", () => {
  test("rejects every call locally without touching fetch", async () => {
    const bridge = createRejectedStorageBridge("Nothing is saved.");
    expect(await bridge({ op: "get", key: "a", shared: false })).toEqual({
      ok: false,
      message: "Nothing is saved.",
    });
    expect(calls.length).toBe(0);
  });
});
