/** Persisted switches, unavailable services, retry and failed saves. */
import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { MemorySettings } from "../types";
import { wholeApi } from "../testApi";

const DEFAULTS = { priming: false, spreading: false, semantic: true, rerank: true, file_text: true, codes_first: false };
let stored: MemorySettings;
let sent: { method: string; path: string; body: Record<string, boolean | null> }[];
let failLoad = false;
let failSave = false;

mock.module("../api", () => ({
  ...wholeApi,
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
  stored = { values: { ...DEFAULTS }, defaults: { ...DEFAULTS }, available: { priming: true, spreading: true, semantic: true, rerank: true, file_text: true, codes_first: true }, rerank_min_engrams: 1000 };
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
  expect(sent[0]!.body).toEqual({ semantic: null, rerank: null, file_text: null, codes_first: null, priming: null, spreading: null });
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

test("every switch has a tooltip that explains it, on focus and on a tap", async () => {
  render(<Memory />);
  await toggle("Priming");
  const names = ["Search by meaning", "Rerank results", "Search inside files", "Typed codes first", "Priming", "Spreading"];
  for (const name of names) {
    const button = screen.getByRole("button", { name: `About ${name}` });
    const tip = document.getElementById(button.getAttribute("aria-describedby") ?? "") as HTMLElement;
    expect(tip.getAttribute("role")).toBe("tooltip");
    expect(tip.textContent?.length ?? 0).toBeGreaterThan(80);
    expect(tip.hidden).toBe(true);
    fireEvent.focus(button);
    expect(tip.hidden).toBe(false);
    fireEvent.keyDown(button, { key: "Escape" });
    expect(tip.hidden).toBe(true);
    fireEvent.click(button);
    expect(tip.hidden).toBe(false);
    fireEvent.blur(button);
  }
  expect(screen.getAllByRole("switch")).toHaveLength(names.length);
});

test("the typed codes switch persists its own choice", async () => {
  render(<Memory />);
  const codes = await toggle("Typed codes first");
  expect(codes.checked).toBe(false);
  fireEvent.click(codes);
  await waitFor(() => expect(codes.checked).toBe(true));
  expect(sent).toEqual([{ method: "PATCH", path: "/api/me/memory", body: { codes_first: true } }]);
});
