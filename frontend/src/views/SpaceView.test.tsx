/**
 * A space's own engram, and the two different ways out of it.
 *
 * Which exit is offered depends on whether anyone else is here, and the two
 * are not interchangeable: leaving is survivable, deleting takes the space's
 * engrams, files, and history permanently. Offering the wrong one — or
 * describing it wrongly — is how somebody destroys a shared space believing
 * they were stepping out of it. The wording is part of the contract, so it
 * is asserted alongside the requests.
 */

import { createContext } from "react";
import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

class FakeApiError extends Error {
  status: number;
  code: string;
  detail?: string;
  constructor(status: number, code: string, detail?: string) {
    super(detail ? `${code}: ${detail}` : code);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

let sent: Array<{ method: string; path: string; body?: unknown }> = [];
let response: () => unknown = () => ({});
let navigated: string[] = [];
let artifacts: unknown[] = [];
let members: { members: Array<{ display_name: string }>; is_owner: boolean } | null;

// Every mock of `../api` must present its whole surface. `mock.module`
// replaces the module for the entire `bun test` run, so a partial mock here
// becomes the module some *other* view imports, and it fails at import time
// with "Export named 'apiDownload' not found" — a long way from the file
// that caused it. Unused entries below are deliberate.
mock.module("../api", () => ({
  ApiError: FakeApiError,
  apiSend: (method: string, path: string, body?: unknown) => {
    sent.push({ method, path, body });
    return Promise.resolve(response());
  },
  apiGet: () => Promise.resolve({ artifacts }),
  apiDownload: () => Promise.resolve(),
}));

mock.module("../IndexProvider", () => ({
  useIndex: () => ({
    // "personal" too: the engram list, and the appearance section under it,
    // only render for a space the index actually holds.
    index: {
      spaces: [
        { alias: "trip", engrams: [] },
        { alias: "personal", engrams: [] },
      ],
    },
    error: null,
    refresh: () => Promise.resolve(),
  }),
}));
mock.module("../useMembers", () => ({
  useMembers: () => ({ members, error: null }),
}));
// Both exports: AppShell imports the context to provide it, and a mock
// missing it breaks that file at import time (see NewEngram.test.tsx).
mock.module("../useMembersSheet", () => ({
  MembersSheetContext: createContext<unknown>(null),
  useMembersSheet: () => ({ openMembers: () => {} }),
}));
mock.module("react-router-dom", () => ({
  ...require("react-router-dom"),
  useNavigate: () => (to: string) => navigated.push(to),
}));

const { default: SpaceView } = await import("./SpaceView");

/** Render the space engram for `space`. */
function renderSpace(space = "trip") {
  render(
    <MemoryRouter initialEntries={[`/s/${space}`]}>
      <Routes>
        <Route path="/s/:space" element={<SpaceView />} />
      </Routes>
    </MemoryRouter>,
  );
}

/** A roster of `n` people, owned by this person unless said otherwise. */
function roster(n: number, is_owner = true) {
  return {
    members: Array.from({ length: n }, (_, i) => ({ display_name: `P${i}` })),
    is_owner,
  };
}

beforeEach(() => {
  sent = [];
  navigated = [];
  artifacts = [];
  response = () => ({});
  members = roster(3);
});

afterEach(cleanup);

test("no space is left or deleted from this screen", () => {
  // Leaving and deleting moved into the members sheet's danger zone — see
  // MembersSheet.test.tsx, which holds the guards. What matters here is that
  // a permanent delete no longer sits one scroll under the engram list.
  renderSpace();
  expect(screen.queryByText(/Leave this space/)).toBeNull();
  expect(screen.queryByText(/Delete this space/)).toBeNull();
});

test("no colour or sea-creature picker is shown on personal or shared spaces", () => {
  renderSpace("personal");
  expect(screen.queryByText("Colour")).toBeNull();
  expect(screen.queryByText("Icon")).toBeNull();
  cleanup();
  renderSpace("trip");
  expect(screen.queryByText("Colour")).toBeNull();
  expect(screen.queryByText("Icon")).toBeNull();
});

test("a space lists its own artifacts, and only those", async () => {
  const made = { artifact_kind: "svg", description: "", version: 1, updated_at: "2026-12-24T07:08:29" };
  artifacts = [
    { ...made, artifact: "a1", space: "trip", title: "Route" },
    { ...made, artifact: "a2", space: "personal", title: "Costs" },
  ];
  renderSpace("trip");
  const link = await screen.findByRole("link", { name: /Route/ });
  expect(link.getAttribute("href")).toBe("/s/trip/artifact/a1");
  expect(screen.queryByText("Costs")).toBeNull();
});
