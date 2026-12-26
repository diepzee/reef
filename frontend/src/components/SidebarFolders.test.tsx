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
const { useFolders } = await import("../useFolders");

/** The trees of every space with folders, loaded as the sidebar loads them. */
function Trees({ what }: { what: "files" | "artifacts" }) {
  const { spaces } = useFolders(true);
  return spaces
    .filter((item) => item.folders.length > 0)
    .map((item) => <SidebarFolders key={item.space} what={what} item={item} />);
}

function show(path = "/files", what: "files" | "artifacts" = "files") {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Trees what={what} />
    </MemoryRouter>,
  );
}

const dragged = { getData: () => JSON.stringify(["attachments/one.txt"]) };

beforeEach(() => {
  window.localStorage.clear();
  sent = [];
  asked = 0;
  writable = true;
});

afterEach(cleanup);

test("each folder links to the Files page showing it", async () => {
  show("/files?space=personal&folder=contracts");
  const row = await screen.findByTitle("House/Contracts");
  expect(row.getAttribute("href")).toBe("/files?space=personal&folder=contracts");
  expect(row.closest(".side-folder-line")!.className).toContain("active");
  expect(screen.getByText("Not in a folder").closest("a")!.getAttribute("href")).toBe(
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

test('dropping on "Not in a folder" takes files out of their folder', async () => {
  show();
  fireEvent.drop((await screen.findByText("Not in a folder")).closest("a")!, { dataTransfer: dragged });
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

/** Every row of the tree, as its text and where it leads. */
function rows() {
  return screen.getAllByRole("link").map((link) => [link.textContent, link.getAttribute("href")]);
}

test("what is in no folder is the last line of the tree", async () => {
  show("/files?space=personal&folder=unsorted");
  await screen.findByTitle("House");
  expect(rows()).toEqual([
    ["House2", "/files?space=personal&folder=house"],
    ["Contracts2", "/files?space=personal&folder=contracts"],
    ["Not in a folder1", "/files?space=personal&folder=unsorted"],
  ]);
  expect(screen.getByText("Not in a folder").closest(".side-folder-line")!.className).toContain("active");
});

test("the Artifacts tree leads to the Artifacts page and counts artifacts", async () => {
  show("/artifacts", "artifacts");
  await screen.findByTitle("House");
  expect(rows()).toEqual([
    ["House2", "/artifacts?space=personal&folder=house"],
    ["Contracts0", "/artifacts?space=personal&folder=contracts"],
    ["Not in a folder4", "/artifacts?space=personal&folder=unsorted"],
  ]);
});

test("a tree marks nothing while the other page is open", async () => {
  show("/artifacts?space=personal&folder=house");
  expect((await screen.findByTitle("House")).closest(".side-folder-line")!.className).not.toContain("active");
});

test("a dropped artifact moves in the Artifacts tree, and only there", async () => {
  const artifact = {
    getData: (type: string) => (type === "application/reef-artifacts" ? JSON.stringify(["a"]) : ""),
  };
  show("/files");
  fireEvent.drop(await screen.findByTitle("House"), { dataTransfer: artifact });
  cleanup();
  show("/artifacts", "artifacts");
  fireEvent.drop(await screen.findByTitle("House"), { dataTransfer: artifact });
  await waitFor(() =>
    expect(sent).toEqual([
      { method: "POST", path: "/api/artifacts/move", body: { artifacts: ["a"], folder_id: "house" } },
    ]),
  );
});
