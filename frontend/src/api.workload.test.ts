import { afterEach, expect, test } from "bun:test";

// Isolated module identity: other view tests mock ../api globally.
const { apiGet, apiSend, ApiError } = await import(new URL("./api.ts?workload", import.meta.url).href);
const originalFetch = globalThis.fetch;
const originalNow = Date.now;
afterEach(() => { globalThis.fetch = originalFetch; Date.now = originalNow; });

test("GET polling honors Retry-After locally, then resumes without replaying writes", async () => {
  let now = 100000;
  Date.now = () => now;
  let calls = 0;
  globalThis.fetch = (async () => {
    calls++;
    return calls === 1 ? new Response(JSON.stringify({error: "rate_limited", detail: "Try later"}), {status: 429, headers: {"Retry-After": "12"}})
      : new Response(JSON.stringify({ok: true}));
  }) as unknown as typeof fetch;
  await expect(apiGet("/api/workload-test")).rejects.toBeInstanceOf(ApiError);
  for (let i=0; i<3; i++) {
    now += 3000;
    await expect(apiGet("/api/workload-test")).rejects.toMatchObject({retryAfter: 12});
  }
  expect(calls).toBe(1);
  now += 3000;
  expect(await apiGet("/api/workload-test")).toEqual({ok: true});
  expect(calls).toBe(2);
  globalThis.fetch = (async () => { calls++; return new Response(JSON.stringify({error:"rate_limited"}), {status:429, headers:{"Retry-After":"60"}}); }) as unknown as typeof fetch;
  await expect(apiSend("POST", "/api/workload-write", {})).rejects.toMatchObject({retryAfter: 60});
  expect(calls).toBe(3);
});
