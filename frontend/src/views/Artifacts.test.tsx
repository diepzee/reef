/** The page with every artifact: search, filter by space, and the empty state. */

import { afterEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { wholeApi } from "../testApi";

let artifacts: Record<string, unknown>[] = [];
let shared: Record<string, unknown>[] = [];
let spaces: Record<string, unknown>[] = [];
let sent: unknown[][] = [];

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: class extends Error {},
  apiGet: (path: string) =>
    Promise.resolve(
      path === "/api/shared" ? { shared } : path === "/api/folders" ? { spaces } : { artifacts },
    ),
  apiSend: (...call: unknown[]) => {
    sent.push(call);
    return Promise.resolve({});
  },
  apiDownload: () => Promise.resolve(),
}));

const { default: Artifacts } = await import("./Artifacts");

function made(artifact: string, space: string, title: string, artifact_kind = "svg") {
  return {
    artifact, space, title, artifact_kind,
    description: "By day", version: 1, updated_at: "2026-12-24T07:08:29",
  };
}

function show(address = "/artifacts") {
  render(<MemoryRouter initialEntries={[address]}><Artifacts /></MemoryRouter>);
}

/** Open a menu by the start of its button's name, and pick an item in it. */
function choose(menu: string, item: string) {
  fireEvent.click(screen.getByRole("button", { name: new RegExp(`^${menu}`) }));
  fireEvent.click(within(screen.getByRole("menu")).getByLabelText(item));
}

function titles() {
  return [...document.querySelectorAll(".page-row-title")].map((title) => title.textContent);
}

afterEach(() => {
  shared = [];
  spaces = [];
  sent = [];
  cleanup();
});

test("lists each with a link and what kind it is", async () => {
  artifacts = [made("a1", "my team", "Costs", "html")];
  show();
  const link = await screen.findByRole("link", { name: /Costs/ });
  expect(link.getAttribute("href")).toBe("/s/my%20team/artifact/a1");
  expect(link.textContent).toContain("Web page");
  // One space needs no filter, and one type neither.
  expect(screen.queryByRole("button", { name: "Space" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Type" })).toBeNull();
});

test("search and space narrow the list together", async () => {
  artifacts = [made("a", "home", "Costs"), made("b", "trip", "Costs"), made("c", "trip", "Route")];
  show();
  await screen.findAllByRole("link");
  choose("Space", "trip (2)");
  expect(titles()).toEqual(["Costs", "Route"]);
  const search = screen.getByRole("searchbox");
  fireEvent.change(search, { target: { value: "day COSTS" } });
  expect(titles()).toEqual(["Costs"]);
  fireEvent.change(search, { target: { value: "nothing" } });
  expect(screen.getByText("No artifact matches this.")).toBeTruthy();
});

test("type, order and groups arrange the list", async () => {
  artifacts = [made("a", "trip", "Route", "html"), made("b", "home", "Costs"), made("c", "home", "Budget")];
  show();
  await screen.findAllByRole("link");
  // Newest first, under the month they were made in.
  expect(titles()).toEqual(["Route", "Costs", "Budget"]);
  expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(1);
  choose("View", "Name");
  expect(titles()).toEqual(["Budget", "Costs", "Route"]);
  expect(screen.queryByRole("heading", { level: 2 })).toBeNull();
  choose("View", "Space");
  const headings = screen.getAllByRole("heading", { level: 2 }).map((each) => each.textContent);
  expect(headings).toEqual(["home", "trip"]);
  choose("View", "Fold all");
  expect(titles()).toEqual([]);
  choose("View", "Unfold all");
  choose("Type", "Web page (1)");
  expect(titles()).toEqual(["Route"]);
  expect(screen.getByText("1 artifact")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
  expect(titles()).toHaveLength(3);
});

test("without artifacts it says how to get one", async () => {
  artifacts = [];
  show();
  expect(await screen.findByText(/keep this in Reef/)).toBeTruthy();
});

test("lists artifacts shared with you without any space name", async () => {
  artifacts = [];
  shared = [
    {
      share_id: "sh-1",
      title: "Team roadmap",
      description: "Q1 milestones",
      kind: "react",
      version: 2,
      created_at: "2026-12-24T07:08:29Z",
      level: "edit",
    },
  ];
  show();
  expect(await screen.findByRole("heading", { name: "Shared with you" })).toBeTruthy();
  const link = screen.getByRole("link", { name: /Team roadmap/ });
  expect(link.getAttribute("href")).toBe("/shared/sh-1");
  expect(link.textContent).toContain("Interactive");
  expect(link.textContent).toContain("Edit");
});

/** One space with "Trips" and "Trips/Rome", and an artifact in each place. */
function filed(writable = true) {
  const folder = (id: string, path: string, parent_id: string | null, total: number) => ({
    id, path, parent_id, name: path.split("/").at(-1), depth: path.split("/").length,
    file_count: 7, total_file_count: 7, artifact_count: 1, total_artifact_count: total,
  });
  spaces = [{
    space: "home", writable, total_files: 9, unsorted_files: 2, total_artifacts: 3, unsorted_artifacts: 1,
    folders: [folder("trips", "Trips", null, 2), folder("rome", "Trips/Rome", "trips", 1)],
  }];
  artifacts = [
    { ...made("a", "home", "Budget"), folder: null },
    { ...made("b", "home", "Packing"), folder: { id: "trips", name: "Trips", path: "Trips" } },
    { ...made("c", "home", "Route"), folder: { id: "rome", name: "Rome", path: "Trips/Rome" } },
  ];
}

test("the folder in the address decides what is listed, subfolders included", async () => {
  filed();
  show("/artifacts?space=home&folder=trips");
  await waitFor(() => expect(titles()).toEqual(["Packing", "Route"]));
  expect(screen.getByRole("link", { name: /Route/ }).textContent).toContain("Rome · ");
  fireEvent.click(screen.getByRole("button", { name: "Trips, choose folder" }));
  // Counts of artifacts, not of the files beside them.
  expect(screen.getAllByRole("menuitemradio").map((item) => item.getAttribute("aria-label"))).toEqual([
    "All artifacts (3)", "Trips (2)", "Trips/Rome (1)", "Not in a folder (1)",
  ]);
  fireEvent.click(screen.getByLabelText("Not in a folder (1)"));
  expect(titles()).toEqual(["Budget"]);
});

test("several move at once, and only those on screen", async () => {
  filed();
  show();
  fireEvent.click(await screen.findByLabelText("Select Budget"));
  fireEvent.click(screen.getByLabelText("Select Packing"));
  fireEvent.click(screen.getByLabelText("Select Route"));
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "k" } });
  expect(titles()).toEqual(["Packing"]);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "" } });
  fireEvent.click(screen.getByLabelText("Select Route"));
  expect(screen.getByText("2 artifacts selected")).toBeTruthy();
  fireEvent.click(screen.getByText("Move to…"));
  fireEvent.change(screen.getByLabelText("Destination folder"), { target: { value: "rome" } });
  fireEvent.click(screen.getByRole("button", { name: "Move" }));
  await waitFor(() =>
    expect(sent).toEqual([["POST", "/api/artifacts/move", { artifacts: ["a", "b"], folder_id: "rome" }]]),
  );
  await waitFor(() => expect(screen.queryByText(/selected/)).toBeNull());
});

test("a dragged row carries its artifact, or every ticked one", async () => {
  filed();
  show();
  const row = (await screen.findByText("Budget")).closest("li")!;
  const carried: string[][] = [];
  const dataTransfer = { setData: (type: string, value: string) => carried.push([type, value]) };
  fireEvent.dragStart(row, { dataTransfer });
  fireEvent.click(screen.getByLabelText("Select Budget"));
  fireEvent.click(screen.getByLabelText("Select Route"));
  fireEvent.dragStart(row, { dataTransfer });
  expect(carried).toEqual([
    ["application/reef-artifacts", '["a"]'],
    ["application/reef-artifacts", '["a","c"]'],
  ]);
});

test("a viewer sees the folders but selects and changes nothing", async () => {
  filed(false);
  show("/artifacts?space=home&folder=trips");
  await waitFor(() => expect(titles()).toEqual(["Packing", "Route"]));
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(document.querySelector("[draggable=true]")).toBeNull();
  expect(screen.queryByRole("button", { name: "Folder actions" })).toBeNull();
});

test("several artifacts are tagged at once, and an address can hold the search", async () => {
  artifacts = [{ ...made("a", "home", "Costs"), tags: ["car"] }, { ...made("b", "home", "Route"), tags: ["car"] }, made("c", "home", "Car")];
  spaces = [{ space: "home", writable: true, total_files: 0, unsorted_files: 0, total_artifacts: 3, unsorted_artifacts: 3, folders: [] }];
  show("/artifacts?q=%23car");
  expect(await screen.findAllByRole("link", { name: "car" })).toHaveLength(2);
  expect(titles()).toEqual(["Costs", "Route"]);
  fireEvent.click(await screen.findByLabelText("Select Costs"));
  fireEvent.click(screen.getByLabelText("Select Route"));
  fireEvent.click(screen.getByText("Tag…"));
  fireEvent.change(screen.getByLabelText("Tag"), { target: { value: "bills" } });
  fireEvent.click(screen.getByRole("button", { name: "Add tag" }));
  await waitFor(() => expect(screen.queryByLabelText("Tag") === null).toBe(true));
  expect(sent).toEqual([
    ["POST", "/api/tags", { refs: ["home/artifact/a", "home/artifact/b"], add: ["bills"] }],
  ]);
});
