/** The page with every artifact: search, filter by space, and the empty state. */

import { afterEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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
  expect(link.textContent).toContain("my team");
  // One space needs no filter.
  expect(screen.queryByRole("group", { name: "Filter by space" })).toBeNull();
});

test("search and space narrow the list together", async () => {
  artifacts = [made("a", "home", "Costs"), made("b", "trip", "Costs"), made("c", "trip", "Route")];
  show();
  fireEvent.click(await screen.findByRole("button", { name: /^trip/ }));
  expect(titles()).toEqual(["Costs", "Route"]);
  const search = screen.getByRole("searchbox");
  fireEvent.change(search, { target: { value: "day COSTS" } });
  expect(titles()).toEqual(["Costs"]);
  fireEvent.change(search, { target: { value: "nothing" } });
  expect(screen.getByText("No artifact matches this.")).toBeTruthy();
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
  const picker = screen.getByLabelText("Choose folder");
  // Counts of artifacts, not of the files beside them.
  expect([...picker.querySelectorAll("option")].map((option) => option.textContent)).toEqual([
    "All artifacts", "Everything in home (3)", "Unsorted (1)", "Trips (2)", "Trips/Rome (1)",
  ]);
  fireEvent.change(picker, { target: { value: JSON.stringify(["home", "unsorted"]) } });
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

test("a viewer sees the folders but selects and changes nothing", async () => {
  filed(false);
  show("/artifacts?space=home&folder=trips");
  await waitFor(() => expect(titles()).toEqual(["Packing", "Route"]));
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(screen.queryByText("New subfolder")).toBeNull();
  expect(screen.queryByText("Delete folder")).toBeNull();
});
