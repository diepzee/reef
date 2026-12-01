/** Persisted switches, unavailable services, retry and failed saves. */
import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { MemorySettings } from "../types";

const DEFAULTS = { priming: false, spreading: false, semantic: true, rerank: true, file_text: true };
let stored: MemorySettings;
let sent: { method: string; path: string; body: Record<string, boolean | null> }[];
let failLoad = false;
let failSave = false;

mock.module("../api", () => ({
  ApiError: class extends Error {},
  apiDownload: () => Promise.resolve(),
  apiGet: async () => {
    if (failLoad) throw new Error("offline");
    return structuredClone(stored);
  },
  apiSend: async (method: string, path: string, body: Record<string, boolean | null>) => {
    sent.push({ method, path, body });
    if (failSave) throw new Error("offline");
    for (const [key, value] of Object.entries(body)) {
      const name = key as keyof typeof DEFAULTS;
      stored.values[name] = value ?? DEFAULTS[name];
    }
    return structuredClone(stored);
  },
}));

const { default: Memory } = await import("./Memory");

beforeEach(() => {
  stored = { values: { ...DEFAULTS }, defaults: { ...DEFAULTS }, available: { priming: true, spreading: true, semantic: true, rerank: true, file_text: true }, rerank_min_engrams: 1000 };
  sent = [];
  failLoad = false;
  failSave = false;
});
afterEach(cleanup);

/** Wait for the loaded switch with an accessible label. */
async function toggle(name: string): Promise<HTMLInputElement> {
  return await screen.findByRole("switch", { name }) as HTMLInputElement;
}

test("each switch persists only its own choice and survives reopening", async () => {
  const view = render(<Memory />);
  const priming = await toggle("Priming");
  expect(priming.checked).toBe(false);
  fireEvent.click(priming);
  await waitFor(() => expect(priming.checked).toBe(true));
  expect(sent).toEqual([{ method: "PATCH", path: "/api/me/memory", body: { priming: true } }]);
  view.unmount();
  render(<Memory />);
  expect((await toggle("Priming")).checked).toBe(true);
  expect((await toggle("Search by meaning")).checked).toBe(true);
});

test("failed save keeps the confirmed choice and lets the person retry", async () => {
  failSave = true;
  render(<Memory />);
  const spreading = await toggle("Spreading");
  fireEvent.click(spreading);
  await screen.findByRole("alert");
  expect(spreading.checked).toBe(false);
  expect(spreading.disabled).toBe(false);
  failSave = false;
  fireEvent.click(spreading);
  await waitFor(() => expect(spreading.checked).toBe(true));
  expect(screen.queryByRole("alert")).toBeNull();
});

test("unavailable services are explained and cannot be changed", async () => {
  stored.available.semantic = false;
  render(<Memory />);
  expect((await toggle("Search by meaning")).disabled).toBe(true);
  expect(screen.getByText(/Currently unavailable/)).toBeDefined();
  expect(screen.getAllByText("Experimental")).toHaveLength(2);
  expect(screen.getByText(/1,000 engrams/)).toBeDefined();
});

test("reset clears overrides and restores defaults", async () => {
  stored.values.priming = true;
  stored.values.semantic = false;
  render(<Memory />);
  await toggle("Priming");
  fireEvent.click(screen.getByRole("button", { name: "Use Reef defaults" }));
  await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Saved"));
  expect((await toggle("Priming")).checked).toBe(false);
  expect((await toggle("Search by meaning")).checked).toBe(true);
  expect(sent[0]!.body).toEqual({ priming: null, spreading: null, semantic: null, rerank: null, file_text: null });
});

test("failed load offers a working retry", async () => {
  failLoad = true;
  render(<Memory />);
  await screen.findByRole("alert");
  expect(screen.queryAllByRole("switch")).toHaveLength(0);
  failLoad = false;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect((await toggle("Priming")).checked).toBe(false);
});
