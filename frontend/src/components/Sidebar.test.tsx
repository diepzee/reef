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

import type { Me } from "../types";
import { ReleaseNotesContext } from "../useReleaseNotes";

let index: unknown = null;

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
});

afterEach(cleanup);

test("every space is linked", () => {
  renderSidebar();
  expect(screen.getByText("trip").closest("a")!.getAttribute("href")).toBe(
    "/s/trip",
  );
});

test("the index, new space, and invite are all reachable", () => {
  renderSidebar();
  expect(screen.getByText("Index").closest("a")!.getAttribute("href")).toBe(
    "/index",
  );
  // The heading itself leads to all files: no row repeats it.
  expect(screen.getByRole("link", { name: "Files" }).getAttribute("href")).toBe("/files");
  expect(screen.queryByText("All files")).toBeNull();
  expect(screen.getByRole("link", { name: "Artifacts" }).getAttribute("href")).toBe("/artifacts");
  // Artifacts and Files are sections of their own, below the spaces.
  const labels = [...document.querySelectorAll(".side-label")].map((label) => label.textContent);
  expect(labels).toEqual(["Workspace", "Spaces", "Artifacts", "Files"]);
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

test("the index row is marked active when you are on it", () => {
  renderSidebar("/index");
  expect(screen.getByText("Index").closest("a")!.className).toContain("active");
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
  expect(screen.getByRole("link", { name: "Index" }).getAttribute("href")).toBe("/index");
  expect(screen.getByRole("link", { name: "Files" }).getAttribute("href")).toBe("/files");
  expect(screen.getByRole("link", { name: "Dream journal" }).getAttribute("href")).toBe("/dreams");
  expect(screen.getByRole("link", { name: "New space" }).getAttribute("href")).toBe("/spaces/new");
  const spacesBtn = screen.getByRole("button", { name: "Spaces" });
  expect(spacesBtn.className).toContain("active");
  fireEvent.click(spacesBtn);
  expect(expanded).toBe(true);
});

test("Files folds open and shut with its own arrow", () => {
  // Shut by default away from the Files page, and it says it can open.
  renderSidebar("/");
  const arrow = screen.getByRole("button", { name: "Expand Files" });
  expect(arrow.getAttribute("aria-expanded")).toBe("false");
  expect(screen.queryByRole("group", { name: "File folders" })).toBeNull();
  fireEvent.click(arrow);
  expect(screen.getByRole("group", { name: "File folders" })).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "Collapse Files" }));
  expect(screen.queryByRole("group", { name: "File folders" })).toBeNull();
  // The choice outlives the page, also on the Files page itself.
  cleanup();
  renderSidebar("/files");
  expect(screen.queryByRole("group", { name: "File folders" })).toBeNull();
});

test("on the Files page the folders are open until you fold them", () => {
  renderSidebar("/files");
  expect(screen.getByRole("group", { name: "File folders" })).toBeDefined();
  expect(screen.queryByRole("group", { name: "Artifact folders" })).toBeNull();
});

test("Artifacts folds like Files, and each remembers its own choice", () => {
  renderSidebar("/artifacts");
  expect(screen.getByRole("group", { name: "Artifact folders" })).toBeDefined();
  expect(screen.queryByRole("group", { name: "File folders" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Collapse Artifacts" }));
  cleanup();
  renderSidebar("/artifacts");
  expect(screen.queryByRole("group", { name: "Artifact folders" })).toBeNull();
  cleanup();
  renderSidebar("/files");
  expect(screen.getByRole("group", { name: "File folders" })).toBeDefined();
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
