/**
 * The folder tree in the sidebar: links to each folder, and a place to drop
 * files on, which a viewer does not get.
 */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { wholeApi } from "../testApi";

let sent: Array<{ method: string; path: string; body?: unknown }> = [];
let asked = 0;
let writable = true;
let household = false;

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: class extends Error {},
  apiGet: () => {
    asked += 1;
    return Promise.resolve({
      spaces: [
        {
          space: "personal",
          writable,
          total_files: 3,
          unsorted_files: 1, total_artifacts: 6, unsorted_artifacts: 4,
          folders: [
            { id: "house", name: "House", path: "House", parent_id: null, depth: 1, file_count: 0, total_file_count: 2, artifact_count: 1, total_artifact_count: 2 },
            { id: "contracts", name: "Contracts", path: "House/Contracts", parent_id: "house", depth: 2, file_count: 2, total_file_count: 2, artifact_count: 0, total_artifact_count: 0 },
          ],
        },
        ...(household
          ? [{ space: "household", writable: true, total_files: 5, unsorted_files: 5, total_artifacts: 0, unsorted_artifacts: 0, folders: [] }]
          : []),
      ],
    });
  },
  apiSend: (method: string, path: string, body?: unknown) => {
    sent.push({ method, path, body });
    return Promise.resolve({});
  },
  apiDownload: () => Promise.resolve(),
}));

const { SidebarFolders } = await import("./SidebarFolders");

function show(path = "/files") {
  render(
    <MemoryRouter initialEntries={[path]}>
      <SidebarFolders />
    </MemoryRouter>,
  );
}

const dragged = { getData: () => JSON.stringify(["attachments/one.txt"]) };

beforeEach(() => {
  window.localStorage.clear();
  sent = [];
  asked = 0;
  writable = true;
  household = false;
});

afterEach(cleanup);

test("each folder links to the Files page showing it", async () => {
  show("/files?space=personal&folder=contracts");
  const row = await screen.findByTitle("House/Contracts");
  expect(row.getAttribute("href")).toBe("/files?space=personal&folder=contracts");
  expect(row.closest(".side-folder-line")!.className).toContain("active");
  expect(screen.getByText("Unsorted").closest("a")!.getAttribute("href")).toBe(
    "/files?space=personal&folder=unsorted",
  );
});

test("dropping files on a folder moves them and reloads the tree", async () => {
  show();
  fireEvent.drop(await screen.findByTitle("House/Contracts"), { dataTransfer: dragged });
  await waitFor(() =>
    expect(sent).toContainEqual({
      method: "POST",
      path: "/api/files/move",
      body: { keys: ["attachments/one.txt"], folder_id: "contracts" },
    }),
  );
  await waitFor(() => expect(asked).toBeGreaterThan(1));
});

test("dropping on Unsorted takes files out of their folder", async () => {
  show();
  fireEvent.drop((await screen.findByText("Unsorted")).closest("a")!, { dataTransfer: dragged });
  await waitFor(() => expect(sent[0]?.body).toEqual({ keys: ["attachments/one.txt"], folder_id: null }));
});

test("a viewer cannot drop, and an unrelated drag does nothing", async () => {
  writable = false;
  show();
  fireEvent.drop(await screen.findByTitle("House"), { dataTransfer: dragged });
  cleanup();
  writable = true;
  show();
  fireEvent.drop(await screen.findByTitle("House"), { dataTransfer: { getData: () => "plain text" } });
  await new Promise((resolve) => setTimeout(resolve, 20));
  expect(sent).toHaveLength(0);
});

test("a folder with subfolders folds shut, and stays shut", async () => {
  show();
  await screen.findByTitle("House/Contracts");
  // Only a folder that holds folders gets an arrow.
  expect(screen.queryByRole("button", { name: /Contracts/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Collapse House" }));
  expect(screen.queryByTitle("House/Contracts")).toBeNull();
  expect(screen.getByTitle("House")).toBeDefined();
  cleanup();
  show();
  await screen.findByTitle("House");
  expect(screen.queryByTitle("House/Contracts")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Expand House" }));
  expect(screen.getByTitle("House/Contracts")).toBeDefined();
});

test("several spaces share one Unsorted line, and only a space with folders is named", async () => {
  household = true;
  show("/files?folder=unsorted");
  const unsorted = (await screen.findByText("Unsorted")).closest("a")!;
  expect(screen.getAllByText("Unsorted")).toHaveLength(1);
  expect(unsorted.getAttribute("href")).toBe("/files?folder=unsorted");
  expect(unsorted.textContent).toContain("10");
  expect(unsorted.closest(".side-folder-line")!.className).toContain("active");
  expect(screen.getByText("personal")).toBeDefined();
  expect(screen.queryByText("household")).toBeNull();
});

test("a count holds the files and the artifacts, as the page it opens does", async () => {
  show();
  expect((await screen.findByTitle("House")).textContent).toBe("House4");
  expect(screen.getByText("Unsorted").closest("a")!.textContent).toBe("Unsorted5");
});
