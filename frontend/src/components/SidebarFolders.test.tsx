/**
 * The folder tree in the sidebar: links to each folder, and a place to drop
 * files on, which a viewer does not get.
 */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

let sent: Array<{ method: string; path: string; body?: unknown }> = [];
let asked = 0;
let writable = true;

// A mock of `../api` replaces the module for the whole run, so it carries
// the whole surface.
mock.module("../api", () => ({
  ApiError: class extends Error {},
  apiGet: () => {
    asked += 1;
    return Promise.resolve({
      spaces: [
        {
          space: "personal",
          writable,
          total_files: 3,
          unsorted_files: 1,
          folders: [
            { id: "house", name: "House", path: "House", parent_id: null, depth: 1, file_count: 0, total_file_count: 2 },
            { id: "contracts", name: "Contracts", path: "House/Contracts", parent_id: "house", depth: 2, file_count: 2, total_file_count: 2 },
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

function show(path = "/files") {
  render(
    <MemoryRouter initialEntries={[path]}>
      <SidebarFolders />
    </MemoryRouter>,
  );
}

const dragged = { getData: () => JSON.stringify(["attachments/one.txt"]) };

beforeEach(() => {
  sent = [];
  asked = 0;
  writable = true;
});

afterEach(cleanup);

test("each folder links to the Files page showing it", async () => {
  show("/files?space=personal&folder=contracts");
  const row = await screen.findByTitle("House/Contracts");
  expect(row.getAttribute("href")).toBe("/files?space=personal&folder=contracts");
  expect(row.className).toContain("active");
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
