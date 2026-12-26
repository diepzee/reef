/**
 * The sidebar: the space list, and the actions that are not spaces.
 *
 * A dot is the mark of a space in this pane, so a link wearing one that
 * isn't a space reads as one — "New space" and "Invite someone" both used to
 * sit in the list and did exactly that. `spaceFolds.test.ts` owns the
 * fold-state arithmetic; what is only visible here is which rows are spaces,
 * and that the active one is marked as such.
 */

import { createContext } from "react";
import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import { wholeApi } from "../testApi";
import type { Me } from "../types";
import { ReleaseNotesContext } from "../useReleaseNotes";

let index: unknown = null;
let folders: unknown[] = [];

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: class extends Error {},
  apiGet: () => Promise.resolve({ spaces: folders }),
}));

mock.module("../IndexProvider", () => ({
  useIndex: () => ({ index, error: null, refresh: () => Promise.resolve() }),
}));
mock.module("../useMembers", () => ({
  useMembers: () => ({ members: null, error: null }),
}));
// Both exports: AppShell imports the context to provide it, and a mock
// missing it breaks that file at import time (see NewEngram.test.tsx).
mock.module("../useMembersSheet", () => ({
  MembersSheetContext: createContext<unknown>(null),
  useMembersSheet: () => ({ openMembers: () => {} }),
}));

const { Sidebar } = await import("./Sidebar");

const ME: Me = {
  person_id: "p1",
  email: "reader@example.com",
  display_name: "Wouter",
  avatar: null,
  view_origin: null,
};

/** Render the sidebar as seen from `path`. */
function renderSidebar(path = "/") {
  render(
    /* Sidebar renders AccountMenu, which calls useReleaseNotes(). Not
       mocked (unlike useMembersSheet above): a mocked module here raced
       against AccountMenu.test.tsx's own dynamic import of the real one
       when the whole suite ran, so a real provider is used instead. */
    <ReleaseNotesContext.Provider
      value={{ unread: false, openReleaseNotes: () => {} }}
    >
      <MemoryRouter initialEntries={[path]}>
        <Sidebar />
      </MemoryRouter>
    </ReleaseNotesContext.Provider>,
  );
}

function space(alias: string) {
  return { alias, version: 1, engrams: [], attachments: [] };
}

beforeEach(() => {
  window.localStorage.clear();
  index = { spaces: [space("trip"), space("home")] };
  folders = [];
});

afterEach(cleanup);

test("every space is linked", () => {
  renderSidebar();
  expect(screen.getByText("trip").closest("a")!.getAttribute("href")).toBe(
    "/s/trip",
  );
});

test("the pages for everything, new space, and invite are all reachable", () => {
  renderSidebar();
  expect(screen.getByText("Engrams").closest("a")!.getAttribute("href")).toBe(
    "/index",
  );
  expect(screen.getByRole("link", { name: "Files" }).getAttribute("href")).toBe("/files");
  expect(screen.getByRole("link", { name: "Artifacts" }).getAttribute("href")).toBe("/artifacts");
  const labels = [...document.querySelectorAll(".side-label")].map((label) => label.textContent);
  expect(labels).toEqual(["Everything", "Spaces"]);
  expect(screen.getByText(/New space/).getAttribute("href")).toBe("/spaces/new");
  expect(screen.getByText(/Invite someone/).getAttribute("href")).toBe(
    "/invite",
  );
});

test("actions that are not spaces do not wear a space's dot", () => {
  // The dot means "this is a space". Lending it to an action makes the pane
  // lie about what it contains.
  renderSidebar();
  const newSpace = screen.getByText(/New space/);
  expect(newSpace.querySelector(".side-dot")).toBeNull();
  const invite = screen.getByText(/Invite someone/);
  expect(invite.querySelector(".side-dot")).toBeNull();
});

test("the engrams row is marked active when you are on it", () => {
  renderSidebar("/index");
  expect(screen.getByText("Engrams").closest("a")!.className).toContain("active");
});

test("a reef with no spaces yet still renders its actions", () => {
  // A brand-new account lands here before it has made anything.
  index = { spaces: [] };
  renderSidebar();
  expect(screen.getByText(/New space/)).toBeDefined();
});

test("collapsed icon rail renders accessible links and expands spaces on click", () => {
  let expanded = false;
  render(
    <ReleaseNotesContext.Provider
      value={{ unread: false, openReleaseNotes: () => {} }}
    >
      <MemoryRouter initialEntries={["/s/trip"]}>
        <Sidebar collapsed onExpand={() => (expanded = true)} />
      </MemoryRouter>
    </ReleaseNotesContext.Provider>,
  );
  expect(screen.getByRole("link", { name: "Home" }).getAttribute("href")).toBe("/");
  expect(screen.getByRole("link", { name: "Engrams" }).getAttribute("href")).toBe("/index");
  expect(screen.getByRole("link", { name: "Files" }).getAttribute("href")).toBe("/files");
  expect(screen.getByRole("link", { name: "Dream journal" }).getAttribute("href")).toBe("/dreams");
  expect(screen.getByRole("link", { name: "New space" }).getAttribute("href")).toBe("/spaces/new");
  const spacesBtn = screen.getByRole("button", { name: "Spaces" });
  expect(spacesBtn.className).toContain("active");
  fireEvent.click(spacesBtn);
  expect(expanded).toBe(true);
});

/** What `/api/folders` says of a space. */
function holding(space: string, files: number, artifacts: number, names: string[] = []) {
  return {
    space, writable: true, total_files: files, unsorted_files: files, total_artifacts: artifacts, unsorted_artifacts: artifacts,
    folders: names.map((name) => ({
      id: name, name, path: name, parent_id: null, depth: 1,
      file_count: 0, total_file_count: 0, artifact_count: 0, total_artifact_count: 0,
    })),
  };
}

/** Two spaces: one with everything, one with only an engram. */
function filled() {
  const engram = (path: string) => ({ path, title: path, tags: [], description: "", references: [] });
  index = {
    spaces: [
      { ...space("trip"), engrams: [engram("route.md"), engram("budget.md")] },
      { ...space("home"), engrams: [engram("bins.md")] },
    ],
  };
  folders = [holding("trip", 7, 3, ["Rome"]), holding("home", 0, 0)];
}

/** The rows of the kinds, as their text and where they lead. */
function kinds() {
  return [...document.querySelectorAll(".side-kind")].map((link) => [link.textContent, link.getAttribute("href")]);
}

test("a space unfolds into its engrams, artifacts and files, and leaves out what it lacks", async () => {
  filled();
  renderSidebar();
  // The pages that cover every space add them up.
  expect((await screen.findByText("7")).closest("a")!.getAttribute("href")).toBe("/files");
  expect(kinds()).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Expand trip" }));
  expect(kinds()).toEqual([
    ["Engrams2", "/index?space=trip"],
    ["Artifacts3", "/artifacts?space=trip"],
    ["Files7", "/files?space=trip"],
  ]);
  fireEvent.click(screen.getByRole("button", { name: "Collapse trip" }));
  fireEvent.click(screen.getByRole("button", { name: "Expand home" }));
  expect(kinds()).toEqual([["Engrams1", "/index?space=home"]]);
});

test("the space and the kind you are in are open, until you fold them", async () => {
  filled();
  renderSidebar("/files?space=trip&folder=Rome");
  expect((await screen.findByTitle("Rome")).closest(".side-folder-line")!.className).toContain("active");
  // Only the kind on screen: the engrams stay folded.
  expect(screen.queryByText("route.md")).toBeNull();
  // The page of all files is another page, so only the folder is marked.
  expect(document.querySelectorAll(".side-item.active, .side-row.active")).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "Collapse Files in trip" }));
  expect(screen.queryByTitle("Rome")).toBeNull();
  // What is folded away is marked by the row that holds it.
  expect(document.querySelector(".side-row.active")!.textContent).toBe("Files7");
  cleanup();
  renderSidebar("/files?space=trip&folder=Rome");
  await screen.findByRole("button", { name: "Expand Files in trip" });
  cleanup();
  renderSidebar("/s/trip/engram/route.md");
  expect(screen.getByText("route.md").className).toContain("active");
  expect(document.querySelectorAll(".side-row.active")).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "Collapse trip" }));
  expect(document.querySelector(".side-row.active")!.textContent).toBe("trip");
});

test("a closed space opens when something is held over it, not when it passes", async () => {
  filled();
  renderSidebar("/files");
  const row = (await screen.findByText("trip")).closest(".side-row")!;
  const now = Date.now;
  try {
    let time = 1000;
    Date.now = () => time;
    fireEvent.dragOver(row);
    time += 200;
    fireEvent.dragOver(row);
    expect(kinds()).toEqual([]);
    time += 400;
    fireEvent.dragOver(row);
    expect(kinds()).toHaveLength(3);
  } finally {
    Date.now = now;
  }
});

test("the arrow on Spaces folds the list away, and this browser remembers it", () => {
  renderSidebar();
  fireEvent.click(screen.getByRole("button", { name: "Collapse Spaces" }));
  expect(screen.queryByText("trip")).toBeNull();
  expect(screen.queryByText(/New space/)).toBeNull();
  expect(screen.getByRole("link", { name: "Files" })).toBeDefined();
  cleanup();
  renderSidebar("/s/trip");
  expect(screen.queryByText("trip")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Expand Spaces" }));
  expect(screen.getByText("trip")).toBeDefined();
});

test("the Spaces icon in the narrow bar opens a list that was folded away", () => {
  renderSidebar();
  fireEvent.click(screen.getByRole("button", { name: "Collapse Spaces" }));
  cleanup();
  render(<MemoryRouter><Sidebar collapsed /></MemoryRouter>);
  fireEvent.click(screen.getByRole("button", { name: "Spaces" }));
  cleanup();
  renderSidebar();
  expect(screen.getByText("trip")).toBeDefined();
});
