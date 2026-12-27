/** Home: a search over everything, what was used lately, and what others shared. */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import { wholeApi } from "../testApi";

let feedback = "";
let indexError: string | null = null;
let shared: unknown[] = [];
let engrams: unknown[] = [];

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: class extends Error {},
  apiGet: (path: string) => {
    if (path === "/api/connect") return Promise.resolve({ feedback });
    if (path === "/api/shared") return Promise.resolve({ shared });
    if (path === "/api/folders") return Promise.resolve({ spaces: [] });
    if (path === "/api/used-lately") {
      return Promise.resolve({ items: [{ kind: "engram", space: "trip", path: "route.md", title: "Route" }] });
    }
    return Promise.resolve({
      total: engrams.length,
      kind_counts: { engram: engrams.length, artifact: 0, file: 0 },
      items: engrams,
    });
  },
}));

mock.module("../IndexProvider", () => ({
  useIndex: () => ({ index: null, rawIndex: null, error: indexError, refresh: () => Promise.resolve() }),
}));

const { default: Home } = await import("./Home");

function show(address = "/") {
  render(<MemoryRouter initialEntries={[address]}><Home /></MemoryRouter>);
}

beforeEach(() => {
  feedback = "";
  indexError = null;
  shared = [{
    share_id: "sh-1", title: "Team roadmap", description: "Milestones", kind: "react", version: 2,
    created_at: "2026-12-24T07:08:29Z", level: "edit",
  }];
  engrams = [{
    kind: "engram", match: null, page: null,
    engram: { space: "trip", path: "tent.md", title: "Tent", description: "", tags: [], updated: "2026-12-24T07:08:29" },
  }];
});

afterEach(cleanup);

test("it shows what was used lately, what was shared, and then everything", async () => {
  show();
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Home");
  expect(await screen.findByRole("heading", { name: "Used lately" })).toBeTruthy();
  const link = await screen.findByRole("link", { name: "Team roadmap" });
  expect(link.getAttribute("href")).toBe("/shared/sh-1");
  expect(link.closest("li")!.textContent).toContain("Interactive · Milestones");
  expect((await screen.findByTitle("Tent")).closest("li")!.textContent).toContain("trip");
  expect(screen.getByRole("link", { name: "Graph" }).getAttribute("href")).toBe("/graph");
});

test("a search puts away what was used lately, and searches what was shared too", async () => {
  show();
  await screen.findByRole("heading", { name: "Used lately" });
  fireEvent.change(screen.getByRole("searchbox", { name: "Search everything" }), { target: { value: "roadmap" } });
  await waitFor(() => expect(screen.queryByText("Used lately") === null).toBe(true));
  expect(screen.getByText("Team roadmap")).toBeTruthy();
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "tent" } });
  await waitFor(() => expect(screen.queryByText("Team roadmap") === null).toBe(true));
});

test("among engrams or files only, no shared artifact is shown", async () => {
  show("/?kind=file");
  await screen.findByTitle("Tent");
  expect(screen.queryByText("Team roadmap")).toBeNull();
  cleanup();
  show("/?kind=artifact");
  expect(await screen.findByText("Team roadmap")).toBeTruthy();
});

test("an empty reef points to where things come from", async () => {
  engrams = [];
  shared = [];
  show();
  const link = await screen.findByRole("link", { name: "Connect an assistant" });
  expect(link.getAttribute("href")).toBe("/connect");
});

test("the first steps are offered while they are not done", async () => {
  show();
  await screen.findByTitle("Tent");
  expect(screen.queryByText(/first answer/)).toBeNull();
  cleanup();
  feedback = "waiting";
  show();
  expect((await screen.findByText(/first answer/)).closest("a")!.getAttribute("href")).toBe("/connect");
});

test("spaces that could not be loaded are explained", () => {
  indexError = "Could not load your spaces.";
  show();
  expect(screen.getByText("Could not load your spaces.")).toBeTruthy();
});
