/** The page of one space: who sees it, its folders, and what one can make or change there. */

import { createContext } from "react";
import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { wholeApi } from "../testApi";
import type { FolderSpace } from "../useFolders";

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
let asked: string[] = [];
let folders: FolderSpace[] = [];
let opened: string[] = [];
let members: { members: Array<{ display_name: string }>; is_owner: boolean } | null;

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: FakeApiError,
  apiSend: (method: string, path: string, body?: unknown) => {
    sent.push({ method, path, body });
    return new Promise((resolve) => resolve(response()));
  },
  apiGet: (path: string) => {
    if (path === "/api/folders") return Promise.resolve({ spaces: folders });
    asked.push(path);
    return Promise.resolve({ total: 0, kind_counts: { engram: 0, artifact: 0, file: 0 }, items: [] });
  },
  apiDownload: () => Promise.resolve(),
}));

const index = {
  spaces: [
    { alias: "trip", engrams: [] },
    { alias: "personal", engrams: [{ path: "meta/persona.md", title: "Persona" }, { path: "plan.md", title: "Plan" }] },
  ],
};
mock.module("../IndexProvider", () => ({
  useIndex: () => ({
    index,
    rawIndex: index,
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
  useMembersSheet: () => ({ openMembers: (space: string) => opened.push(space) }),
}));
mock.module("react-router-dom", () => ({
  ...require("react-router-dom"),
  useNavigate: () => (to: string) => navigated.push(to),
}));

const { default: SpaceView } = await import("./SpaceView");

/** Render the page of `space`, perhaps with a folder open. */
function renderSpace(space = "trip", search = "") {
  render(
    <MemoryRouter initialEntries={[`/s/${space}${search}`]}>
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

/** A space with "House" and in it "House/Contracts". */
function holding(space: string, writable = true): FolderSpace {
  const counts = { file_count: 1, total_file_count: 2, artifact_count: 0, total_artifact_count: 1 };
  return {
    space, writable, total_files: 5, unsorted_files: 3, total_artifacts: 2, unsorted_artifacts: 1,
    folders: [
      { id: "house", name: "House", path: "House", parent_id: null, depth: 1, ...counts },
      { id: "contracts", name: "Contracts", path: "House/Contracts", parent_id: "house", depth: 2, ...counts },
    ],
  };
}

/** Open a menu and pick an item in it. */
function pick(menu: string, item: string) {
  fireEvent.click(screen.getByRole("button", { name: menu }));
  fireEvent.click(within(screen.getByRole("menu")).getByText(item));
}

/** What the menu called `menu` offers. */
function offers(menu: string) {
  fireEvent.click(screen.getByRole("button", { name: menu }));
  const items = within(screen.getByRole("menu")).getAllByRole("menuitem").map((item) => item.textContent);
  fireEvent.click(screen.getByRole("button", { name: menu }));
  return items;
}

/** The visible folder links, separate from their disclosure controls. */
const folderLinks = () =>
  [...document.querySelectorAll(".folder-open")].map((chip) => [chip.getAttribute("aria-label"), chip.getAttribute("href")]);

beforeEach(() => {
  sent = [];
  navigated = [];
  asked = [];
  opened = [];
  folders = [holding("trip"), holding("personal")];
  response = () => ({});
  members = roster(3);
});

afterEach(cleanup);

test("no space is left or deleted from this screen", () => {
  // Leaving and deleting moved into the members sheet's danger zone — see
  // MembersSheet.test.tsx, which holds the guards. What matters here is that
  // a permanent delete no longer sits one scroll under the list.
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

test("it says who sees the space, and opens the members of a shared one", () => {
  renderSpace("personal");
  expect(screen.getByText("only you")).toBeTruthy();
  cleanup();
  renderSpace("trip");
  fireEvent.click(screen.getByRole("button", { name: /3 people/ }));
  expect(opened).toEqual(["trip"]);
});

test("the list is of this space, with its folders above it until one searches", async () => {
  renderSpace("trip");
  await waitFor(() =>
    expect(folderLinks()).toEqual([["Open House", "/s/trip?folder=house"]]),
  );
  expect(asked.find((path) => path.startsWith("/api/items?"))).toContain("space=trip");
  fireEvent.change(screen.getByRole("searchbox", { name: "Search trip" }), { target: { value: "tent" } });
  await waitFor(() => expect(folderLinks()).toEqual([]));
});

test("a folder opens in the same page, with the way back above it", async () => {
  renderSpace("trip", "?folder=contracts");
  expect(await screen.findByRole("heading", { level: 1, name: "Contracts" })).toBeTruthy();
  const back = within(screen.getByRole("navigation", { name: "Back to" })).getAllByRole("link");
  expect(back.map((link) => [link.textContent, link.getAttribute("href")])).toEqual([
    ["← trip", "/s/trip"],
    ["House", "/s/trip?folder=house"],
  ]);
  expect(asked[0]).toContain("folder=contracts");
  expect(folderLinks()).toEqual([]);
  cleanup();
  renderSpace("trip", "?folder=house");
  await waitFor(() => expect(folderLinks()).toEqual([["Open Contracts", "/s/trip?folder=contracts"]]));
  cleanup();
  renderSpace("trip", "?folder=gone");
  expect(await screen.findByRole("heading", { name: "This folder is gone" })).toBeTruthy();
});

test("New offers what can be made where one is", async () => {
  renderSpace("personal");
  await screen.findByRole("button", { name: "New" });
  expect(offers("New")).toEqual(["Engram", "Files…", "Folder"]);
  pick("New", "Engram");
  expect(navigated).toEqual(["/s/personal/new"]);
  cleanup();
  renderSpace("trip");
  await screen.findByRole("button", { name: "New" });
  expect(offers("New")).toEqual(["Engram", "Files…", "Folder"]);
  cleanup();
  renderSpace("trip", "?folder=house");
  await screen.findByRole("button", { name: "New" });
  expect(offers("New")).toEqual(["Engram", "Files…", "Subfolder"]);
  pick("New", "Engram");
  expect(navigated).toContain("/s/trip/new?folder=house");
});

test("a folder is made here, and only when its name is saved", async () => {
  renderSpace("trip", "?folder=house");
  await screen.findByRole("button", { name: "New" });
  pick("New", "Subfolder");
  expect(sent).toEqual([]);
  fireEvent.change(screen.getByLabelText("New folder in House"), { target: { value: " Receipts " } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(sent).toEqual([{ method: "POST", path: "/api/folders", body: { space: "trip", name: "Receipts", parent_id: "house" } }]),
  );
});

test("the open folder is renamed, or moved to the top level", async () => {
  renderSpace("trip", "?folder=contracts");
  await screen.findByRole("button", { name: "Change this folder" });
  pick("Change this folder", "Rename");
  fireEvent.change(screen.getByLabelText("New name for Contracts"), { target: { value: "Leases" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(screen.queryByLabelText("New name for Contracts") === null).toBe(true));
  pick("Change this folder", "Move");
  fireEvent.change(screen.getByLabelText("Move Contracts into"), { target: { value: "" } });
  fireEvent.click(screen.getByRole("button", { name: "Move" }));
  await waitFor(() =>
    expect(sent).toEqual([
      { method: "PATCH", path: "/api/folders/contracts", body: { name: "Leases" } },
      { method: "PATCH", path: "/api/folders/contracts", body: { parent_id: null } },
    ]),
  );
});

test("deleting a folder says that nothing in it is deleted, and goes one up", async () => {
  renderSpace("trip", "?folder=contracts");
  await screen.findByRole("button", { name: "Change this folder" });
  pick("Change this folder", "Delete folder");
  expect(screen.getByRole("alertdialog").textContent).toContain("Nothing in them is deleted");
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(sent).toEqual([]);
  pick("Change this folder", "Delete folder");
  fireEvent.click(screen.getByRole("button", { name: "Yes, delete folder" }));
  await waitFor(() => expect(navigated).toEqual(["/s/trip?folder=house"]));
  expect(sent.map(({ method, path }) => [method, path])).toEqual([["DELETE", "/api/folders/contracts"]]);
});

test("what is dropped on a folder moves there, and on the tray out of any folder", async () => {
  renderSpace("trip");
  const drop = (name: RegExp, data: string) =>
    fireEvent.drop(screen.getByRole("link", { name }), { dataTransfer: { getData: () => data } });
  await screen.findByRole("link", { name: /House/ });
  drop(/House/, JSON.stringify({ refs: ["trip/file/f1", "trip/artifact/a1"] }));
  await waitFor(() => expect(sent).toHaveLength(1));
  drop(/Not in a folder/, JSON.stringify({ refs: ["trip/file/f2"] }));
  await waitFor(() => expect(sent).toHaveLength(2));
  // Something else than a row of the list.
  drop(/House/, "https://example.com");
  expect(sent.map(({ path, body }) => [path, body])).toEqual([
    ["/api/items/move", { refs: ["trip/file/f1", "trip/artifact/a1"], folder_id: "house" }],
    ["/api/items/move", { refs: ["trip/file/f2"], folder_id: null }],
  ]);
});

test("a drop that is refused says why", async () => {
  response = () => {
    throw new FakeApiError(404, "not_found", "that artifact is gone");
  };
  renderSpace("trip");
  fireEvent.drop(await screen.findByRole("link", { name: /House/ }), {
    dataTransfer: { getData: () => JSON.stringify({ refs: ["trip/artifact/a1"] }) },
  });
  expect((await screen.findByRole("alert")).textContent).toContain("that artifact is gone");
});

test("beside what is in no folder stand the folders to drop it on", async () => {
  renderSpace("trip", "?folder=unsorted");
  await waitFor(() => expect(folderLinks()).toEqual([["Open House", "/s/trip?folder=house"]]));
});

test("who may only read sees the folders and can change nothing", async () => {
  folders = [holding("trip", false)];
  renderSpace("trip", "?folder=house");
  await screen.findByRole("heading", { name: "House" });
  expect(screen.queryByRole("button", { name: "New" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Change this folder" })).toBeNull();
});

test("the engrams that steer the assistant stand apart, and stay reachable", () => {
  renderSpace("personal");
  expect(screen.getByText("What steers your assistant (1)")).toBeTruthy();
  expect(screen.getByText("Persona").closest("a")!.getAttribute("href")).toBe("/s/personal/engram/meta/persona.md");
  cleanup();
  renderSpace("trip");
  expect(screen.queryByText(/What steers/)).toBeNull();
});

test("a space one does not have says so", () => {
  renderSpace("other");
  expect(screen.getByText("You have no space called other.")).toBeTruthy();
});

test("a missing folder offers no creation at the space root", async () => {
  renderSpace("trip", "?folder=gone");
  await screen.findByRole("heading", { name: "This folder is gone" });
  expect(screen.queryByRole("button", { name: "New" })).toBeNull();
});
