/** The folders above a list: links into them, and places to drop things on. */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import { wholeApi } from "../testApi";
import type { FolderSpace } from "../useFolders";

let sent: unknown[] = [];

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: class extends Error {},
  apiSend: (...call: unknown[]) => {
    sent.push(call);
    return Promise.resolve({});
  },
}));

const { FolderRow } = await import("./FolderRow");

const HOME: FolderSpace = {
  space: "home", writable: true, total_files: 3, unsorted_files: 1, total_artifacts: 6, unsorted_artifacts: 4,
  folders: [
    { id: "house", name: "House", path: "House", parent_id: null, depth: 1, file_count: 0, total_file_count: 2, artifact_count: 1, total_artifact_count: 2 },
    { id: "contracts", name: "Contracts", path: "House/Contracts", parent_id: "house", depth: 2, file_count: 2, total_file_count: 2, artifact_count: 0, total_artifact_count: 0 },
  ],
};

function show(folder = "", what: "files" | "artifacts" = "files", item = HOME) {
  return render(<MemoryRouter><FolderRow what={what} item={item} folder={folder} /></MemoryRouter>);
}
const chips = () => screen.queryAllByRole("link").map((link) => link.textContent);
const holding = (things: unknown, type = "files") => ({
  getData: (asked: string) => (asked === `application/reef-${type}` ? JSON.stringify(things) : ""),
});

beforeEach(() => {
  sent = [];
});
afterEach(cleanup);

test("it shows one level: the folders here, the way up, and what is in none", () => {
  show();
  expect(chips()).toEqual(["House2", "Not in a folder1"]);
  expect(screen.getByTitle("House").getAttribute("href")).toBe("/files?space=home&folder=house");
  cleanup();
  show("house");
  expect(chips()).toEqual(["Contracts2", "Not in a folder1"]);
  cleanup();
  show("contracts");
  expect(chips()).toEqual(["Up to House2", "Not in a folder1"]);
  cleanup();
  show("unsorted", "artifacts");
  expect(chips()).toEqual(["House2", "Not in a folder4"]);
  expect(screen.getByTitle("Not in a folder").getAttribute("aria-current")).toBe("page");
});

test("a space without folders has no row", () => {
  expect(show("", "files", { ...HOME, folders: [] }).container.innerHTML).toBe("");
});

test("what is dropped on a folder moves there, and the lists hear of it", async () => {
  let told = 0;
  const hear = () => (told += 1);
  window.addEventListener("reef:folders-changed", hear);
  show();
  fireEvent.drop(screen.getByTitle("House"), { dataTransfer: holding(["a.txt"]) });
  fireEvent.drop(screen.getByTitle("Not in a folder"), { dataTransfer: holding(["b.txt"]) });
  await waitFor(() => expect(told).toBe(2));
  window.removeEventListener("reef:folders-changed", hear);
  expect(sent).toEqual([
    ["POST", "/api/files/move", { keys: ["a.txt"], folder_id: "house" }],
    ["POST", "/api/files/move", { keys: ["b.txt"], folder_id: null }],
  ]);
});

test("artifacts move on their own page, and an unrelated drag does nothing", () => {
  show("", "artifacts");
  fireEvent.drop(screen.getByTitle("House"), { dataTransfer: holding(["a.txt"]) });
  expect(sent).toEqual([]);
  fireEvent.drop(screen.getByTitle("House"), { dataTransfer: holding(["a1"], "artifacts") });
  expect(sent).toEqual([["POST", "/api/artifacts/move", { artifacts: ["a1"], folder_id: "house" }]]);
});

test("a viewer cannot drop", () => {
  show("", "files", { ...HOME, writable: false });
  fireEvent.drop(screen.getByTitle("House"), { dataTransfer: holding(["a.txt"]) });
  expect(sent).toEqual([]);
});
