/**
 * Unit tests for app-side storage bridges (`src/artifactStorage.ts`):
 * signed-in API bridge (CSRF, keepalive, every error code), rejected bridge,
 * and public link one-shot read-only bridge.
 */

import { afterEach, beforeEach, describe, expect, test } from "bun:test";

import {
  createApiStorageBridge,
  createPublicLinkStorageBridge,
  createRejectedStorageBridge,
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
    let conflicts = 0;
    const bridge = createApiStorageBridge({
      dataUrl: "/api/artifacts/personal/a1/data",
      version: 3,
      onVersionConflict: () => {
        conflicts += 1;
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
    expect(conflicts).toBe(1);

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
      const res = await bridge({ op: "delete", key: "k", shared: true });
      expect(res).toEqual({ ok: false, message: detail });
    }
  });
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
