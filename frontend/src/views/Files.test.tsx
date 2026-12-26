/**
 * The file library organizes stored files by space, type or date, hides
 * descriptions until asked, never exposes storage keys as names, and asks
 * the server for the right search, filter, sort and page.
 */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { wholeApi } from "../testApi";

class FakeApiError extends Error {}

let asked: string[] = [];
let folderAnswer: { spaces: import("../useFolders").FolderSpace[] } = { spaces: [] };
let sent: { method: string; path: string; body: unknown }[] = [];
let answer: (path: string) => unknown = () => ({ total: 0, spaces: [], files: [] });

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: FakeApiError,
  apiGet: (path: string) => {
    if (path === "/api/folders") return Promise.resolve(folderAnswer);
    asked.push(path);
    try {
      return Promise.resolve(answer(path));
    } catch (problem) {
      return Promise.reject(problem);
    }
  },
  apiSend: (method: string, path: string, body: unknown) => {
    sent.push({ method, path, body });
    if (path === "/api/tags") {
      const { refs, add = [] } = body as { refs: string[]; add?: string[] };
      return Promise.resolve({ tagged: refs.map((ref) => ({ ref, tags: add })) });
    }
    return Promise.resolve({});
  },
  apiDownload: () => Promise.resolve(),
}));

const {
  default: Files,
  cleanFilename,
  dateBucketOf,
  displayNameOf,
  formatBadgeOf,
  groupFiles,
  kindOf,
  markOf,
  readingOf,
  sizeOf,
} = await import("./Files");

/** Build a library file fixture with sensible defaults. */
function file(name: string, extra: object = {}) {
  return {
    space: "personal",
    key: `attachments/${name || "0123456789abcdef0123456789abcdef-0123456789abcdef"}`,
    filename: name,
    mime: "text/plain",
    size: 1200,
    description: "",
    added: "2026-12-16T10:00:00",
    text_status: "read",
    pages: null,
    engram: null,
    dropped: false,
    ...extra,
  };
}

/** Render the Files view inside a router. */
function show(address = "/files") {
  render(
    <MemoryRouter initialEntries={[address]}>
      <Files />
    </MemoryRouter>,
  );
}

/** Open a menu by the start of its button's name, and pick an item in it. */
function pick(menu: string, item: string) {
  fireEvent.click(screen.getByRole("button", { name: new RegExp(`^${menu}`) }));
  fireEvent.click(within(screen.getByRole("menu")).getByLabelText(item));
}

beforeEach(() => {
  folderAnswer = { spaces: [] };
  sent = [];
  asked = [];
  answer = () => ({ total: 0, spaces: [], files: [] });
});

afterEach(cleanup);

/** Provide a writable or read-only space with a nested folder. */
function folders(writable = true) {
  folderAnswer = { spaces: [{ space: "personal", writable, total_files: 2, unsorted_files: 2, total_artifacts: 0, unsorted_artifacts: 0,
    folders: [{ id: "house", name: "House", path: "House", parent_id: null, depth: 1, file_count: 0, total_file_count: 0, artifact_count: 0, total_artifact_count: 0 },
      { id: "contracts", name: "Contracts", path: "House/Contracts", parent_id: "house", depth: 2, file_count: 0, total_file_count: 0, artifact_count: 0, total_artifact_count: 0 }] }] };
  answer = () => ({ total: 2, spaces: ["personal"], files: [file("one.txt"), file("two.txt")] });
}

test("folder picker filters files and supports creating empty subfolders", async () => {
  folders();
  show();
  await screen.findByText("one.txt");
  pick("All files", "House (0)");
  await waitFor(() => expect(asked.some((path) => path.includes("folder=house"))).toBe(true));
  pick("Folder actions", "New subfolder");
  // Nothing is sent until the name is typed and saved.
  expect(sent).toHaveLength(0);
  fireEvent.change(screen.getByLabelText("New folder in House"), { target: { value: " Receipts " } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(sent).toContainEqual({ method: "POST", path: "/api/folders", body: { space: "personal", name: "Receipts", parent_id: "house" } }));
});

test("selection moves several files through a keyboard accessible picker", async () => {
  folders(); show();
  fireEvent.click(await screen.findByLabelText("Select one.txt"));
  fireEvent.click(screen.getByLabelText("Select two.txt"));
  expect(screen.getByText("2 files selected")).toBeDefined();
  fireEvent.click(screen.getByText("Move to…"));
  fireEvent.change(screen.getByLabelText("Destination folder"), { target: { value: "contracts" } });
  fireEvent.click(screen.getByRole("button", { name: "Move" }));
  await waitFor(() => expect(sent).toContainEqual({ method: "POST", path: "/api/files/move", body: { keys: ["attachments/one.txt", "attachments/two.txt"], folder_id: "contracts" } }));
});

test("several files are tagged at once, and the list shows it without loading again", async () => {
  folders(); show();
  fireEvent.click(await screen.findByLabelText("Select one.txt"));
  fireEvent.click(screen.getByLabelText("Select two.txt"));
  fireEvent.click(screen.getByText("Tag…"));
  fireEvent.change(screen.getByLabelText("Tag"), { target: { value: "car" } });
  const loaded = asked.filter((path) => path.startsWith("/api/files?")).length;
  fireEvent.click(screen.getByRole("button", { name: "Add tag" }));
  expect(await screen.findAllByRole("link", { name: "car" })).toHaveLength(2);
  expect(sent).toEqual([
    { method: "POST", path: "/api/tags", body: { refs: ["personal/file/attachments/one.txt", "personal/file/attachments/two.txt"], add: ["car"] } },
  ]);
  expect(asked.filter((path) => path.startsWith("/api/files?"))).toHaveLength(loaded);
  expect(screen.queryByText("2 files selected")).toBeNull();
});

test("a file is tagged in its preview, by those who may change it", async () => {
  /** The list, and for the preview a file without text. */
  const quiet = () => {
    const list = answer;
    answer = (path) => (path.startsWith("/api/files/text") ? { page: 1, pages: 0, text: "" } : list(path));
  };
  folders(); quiet(); show();
  fireEvent.click(await screen.findByRole("button", { name: "one.txt" }));
  fireEvent.change(screen.getByLabelText("Add a tag"), { target: { value: "car" } });
  fireEvent.click(screen.getByRole("button", { name: "Add" }));
  // In the preview and in its row.
  expect(await screen.findAllByRole("link", { name: "car" })).toHaveLength(2);
  cleanup();
  folders(false); quiet(); show();
  fireEvent.click(await screen.findByRole("button", { name: "one.txt" }));
  expect(screen.queryByLabelText("Add a tag")).toBeNull();
});

test("after a file loses a tag, a list that was searched loads again", async () => {
  folders();
  answer = () => ({ total: 1, spaces: ["personal"], files: [file("one.txt", { tags: ["car"] })] });
  const loads = () => asked.filter((path) => path.startsWith("/api/files?")).length;
  /** Take the tag off through the tick boxes. */
  const untag = async () => {
    fireEvent.click(await screen.findByLabelText("Select one.txt"));
    fireEvent.click(screen.getByText("Tag…"));
    fireEvent.change(screen.getByLabelText("Tag"), { target: { value: "car" } });
    fireEvent.click(screen.getByRole("button", { name: "Remove tag" }));
    await waitFor(() => expect(screen.queryByLabelText("Tag") === null).toBe(true));
  };
  show("/files?q=%23car");
  await untag();
  await waitFor(() => expect(loads()).toBe(2));
  cleanup();
  asked = [];
  show();
  await untag();
  expect(loads()).toBe(1);
});

test("unticking everything puts the tag form away", async () => {
  folders(); show();
  fireEvent.click(await screen.findByLabelText("Select one.txt"));
  fireEvent.click(screen.getByText("Tag…"));
  fireEvent.click(screen.getByLabelText("Select one.txt"));
  fireEvent.click(screen.getByLabelText("Select two.txt"));
  expect(screen.queryByLabelText("Tag")).toBeNull();
  expect(screen.getByText("Move to…")).toBeDefined();
});

test("an address can hold the search", async () => {
  show("/files?q=%23car");
  await waitFor(() => expect(asked.some((path) => path.includes("q=%23car"))).toBe(true));
  expect(screen.getByRole<HTMLInputElement>("searchbox").value).toBe("#car");
});

test("folder deletion confirms that files are kept, in no folder", async () => {
  folders(); show(); await screen.findByText("one.txt");
  pick("All files", "House (0)");
  pick("Folder actions", "Delete folder");
  const question = screen.getByRole("alertdialog");
  expect(question.textContent).toContain("not in a folder");
  expect(question.textContent).toContain("Nothing in them is deleted");
  // Cancel sends nothing.
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(sent).toHaveLength(0);
  pick("Folder actions", "Delete folder");
  fireEvent.click(screen.getByRole("button", { name: "Yes, delete folder" }));
  await waitFor(() => expect(sent[0]?.method).toBe("DELETE"));
});

test("with one space, a folder can be made without choosing the space first", async () => {
  folders(); show(); await screen.findByText("one.txt");
  pick("Folder actions", "New folder");
  fireEvent.change(screen.getByLabelText("New folder in personal"), { target: { value: "Work" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(sent).toContainEqual({ method: "POST", path: "/api/folders", body: { space: "personal", name: "Work", parent_id: null } }));
});

test("viewers can browse folders but cannot select or change files", async () => {
  folders(false); show(); await screen.findByText("one.txt");
  pick("All files", "House (0)");
  expect(screen.queryByRole("button", { name: "Folder actions" })).toBeNull();
  expect(screen.queryByLabelText("Select one.txt")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "one.txt" }));
  expect(screen.queryByText("Move to…")).toBeNull();
});

test("a dragged row carries its file, or every ticked file", async () => {
  folders(); show();
  const link = await screen.findByText("one.txt");
  let payload = "";
  const dataTransfer = { setData: (_type: string, value: string) => { payload = value; } };
  fireEvent.dragStart(link.closest("li")!, { dataTransfer });
  expect(JSON.parse(payload)).toEqual(["attachments/one.txt"]);
  fireEvent.click(screen.getByLabelText("Select one.txt"));
  fireEvent.click(screen.getByLabelText("Select two.txt"));
  fireEvent.dragStart(link.closest("li")!, { dataTransfer });
  expect(JSON.parse(payload)).toEqual(["attachments/one.txt", "attachments/two.txt"]);
});

test("an open folder asks for its subfolders too and marks where each file sits", async () => {
  folders();
  answer = () => ({ total: 2, spaces: ["personal"], files: [
    file("one.txt", { folder: { id: "house", path: "House", name: "House" } }),
    file("two.txt", { folder: { id: "contracts", path: "House/Contracts", name: "Contracts" } }),
  ] });
  render(
    <MemoryRouter initialEntries={["/files?space=personal&folder=house"]}>
      <Files />
    </MemoryRouter>,
  );
  const two = await screen.findByText("two.txt");
  expect(asked.some((path) => path.includes("folder=house") && path.includes("subfolders=true"))).toBe(true);
  expect(two.closest("li")!.querySelector(".files-row-folder")!.textContent).toBe("Contracts");
  expect(screen.getByText("one.txt").closest("li")!.querySelector(".files-row-folder")).toBeNull();
});

test("what is in no folder does not ask for subfolders", async () => {
  folders();
  render(
    <MemoryRouter initialEntries={["/files?space=personal&folder=unsorted"]}>
      <Files />
    </MemoryRouter>,
  );
  await screen.findByText("one.txt");
  expect(asked.some((path) => path.includes("subfolders"))).toBe(false);
});

test("the chosen folder comes from the address", async () => {
  folders();
  render(
    <MemoryRouter initialEntries={["/files?space=personal&folder=contracts"]}>
      <Files />
    </MemoryRouter>,
  );
  await waitFor(() => expect(asked.some((path) => path.includes("folder=contracts") && path.includes("space=personal"))).toBe(true));
  expect(await screen.findByRole("button", { name: "Contracts, choose folder" })).toBeDefined();
});

test("descriptions stay hidden until a row is expanded", async () => {
  answer = () => ({
    total: 1,
    spaces: ["personal"],
    files: [
      file("lease 2026.pdf", {
        mime: "application/pdf",
        kind: "pdf",
        description: "The signed apartment lease with rent and notice terms.",
        engram: { path: "contracts/lease.md", title: "Lease" },
      }),
    ],
  });
  show();

  // The name opens the preview panel; it is not a download link.
  const link = await screen.findByText("lease 2026.pdf");
  expect(link.getAttribute("href")).toBeNull();
  expect(screen.getByText("1 file")).toBeDefined();
  // The engram, size, description and reading status are kept out of the row.
  expect(screen.queryByText("Lease")).toBeNull();
  expect(screen.queryByText("1 kB")).toBeNull();
  expect(screen.queryByText(/signed apartment lease/)).toBeNull();
  expect(screen.queryByText("Read")).toBeNull();

  // Opening the row reveals description, reading state, MIME type and open button.
  const toggle = screen.getByRole("button", { name: "lease 2026.pdf" });
  expect(toggle.getAttribute("aria-expanded")).toBe("false");
  fireEvent.click(toggle);

  expect(toggle.getAttribute("aria-expanded")).toBe("true");
  expect(screen.getByText("The signed apartment lease with rent and notice terms.")).toBeDefined();
  expect(screen.getByText("Read")).toBeDefined();
  expect(screen.getByText("1 kB")).toBeDefined();
  expect(screen.getByText("Lease").getAttribute("href")).toBe("/s/personal/engram/contracts/lease.md");
  expect(screen.getByText("Open file").getAttribute("href")).toBe(
    "/api/files/personal/attachments/lease%202026.pdf",
  );

  // Toggling again folds the details away.
  fireEvent.click(screen.getByRole("button", { name: "lease 2026.pdf" }));
  expect(screen.queryByText(/signed apartment lease/)).toBeNull();
});

test("a dropped file does not repeat its name as a description even when expanded", async () => {
  answer = () => ({
    total: 1,
    spaces: ["personal"],
    files: [file("a.txt", { dropped: true, description: "Jumpstart source file: a.txt" })],
  });
  show();
  await screen.findByText("a.txt");
  expect(screen.queryByText(/Jumpstart source file/)).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "a.txt" }));
  expect(screen.queryByText(/Jumpstart source file/)).toBeNull();
  expect(screen.getByText("Added from a file drop.")).toBeDefined();
});

test("unnamed and path-like filenames never show storage keys or directory paths", async () => {
  const storageTail = "0123456789abcdef0123456789abcdef-0123456789abcdef";
  answer = () => ({
    total: 2,
    spaces: ["personal"],
    files: [
      file("", {
        key: `attachments/${storageTail}`,
        mime: "image/png",
        kind: "image",
        description: "Boiler plate photo",
      }),
      file("/Users/wouter/Desktop/Taxes 2025/receipt.pdf", {
        key: "attachments/receipt-key",
        mime: "application/pdf",
        kind: "pdf",
      }),
    ],
  });
  show();

  expect(await screen.findByText("Untitled image")).toBeDefined();
  expect(screen.getByText("receipt.pdf")).toBeDefined();
  expect(screen.queryByText(new RegExp(storageTail))).toBeNull();
  expect(screen.queryByText(/\/Users\/wouter/)).toBeNull();
});

test("search, space, type and sort order go to the server", async () => {
  answer = () => ({
    total: 2,
    spaces: ["personal", "trip"],
    space_counts: { personal: 1, trip: 1 },
    kind_counts: { pdf: 1, image: 1, document: 0, text: 0, other: 0 },
    files: [
      file("lease.pdf", { space: "personal", mime: "application/pdf", kind: "pdf" }),
      file("map.png", { space: "trip", mime: "image/png", kind: "image" }),
    ],
  });
  show();
  await screen.findByText("lease.pdf");

  pick("Space", "trip (1)");
  pick("Type", "PDFs (1)");
  pick("View", "Name");
  fireEvent.change(screen.getByLabelText("Search files"), { target: { value: " lease " } });

  await waitFor(() => {
    const last = new URLSearchParams(asked.at(-1)!.split("?")[1]);
    expect(last.get("q")).toBe("lease");
    expect(last.get("space")).toBe("trip");
    expect(last.get("kind")).toBe("pdf");
    expect(last.get("sort")).toBe("name");
    expect(last.get("offset")).toBe("0");
  });
  // Each filter says in its own button what it does, and is undone there.
  pick("Space: trip", "All spaces (2)");
  pick("Type: PDFs", "All types (2)");
  await waitFor(() => {
    const last = new URLSearchParams(asked.at(-1)!.split("?")[1]);
    expect([last.get("space"), last.get("kind"), last.get("q")]).toEqual([null, null, "lease"]);
  });
});

test("a space filter goes together with no folder, but leaves an open folder", async () => {
  folders();
  folderAnswer.spaces.push({ ...folderAnswer.spaces[0]!, space: "trip", folders: [] });
  answer = () => ({ total: 1, spaces: ["personal", "trip"], files: [file("one.txt")] });
  /** The space and folder that were asked for last. */
  const last = () => {
    const params = new URLSearchParams(asked.at(-1)!.split("?")[1]);
    return [params.get("space"), params.get("folder")];
  };
  show();
  await screen.findByText("one.txt");
  pick("All files", "Not in a folder (4)");
  pick("Space", "trip");
  await waitFor(() => expect(last()).toEqual(["trip", "unsorted"]));
  pick("Not in a folder", "House (0)");
  // The folder is in "personal", so the page goes there.
  pick("House", "House/Contracts (0)");
  await waitFor(() => expect(last()).toEqual(["personal", "contracts"]));
  // Leaving a folder lets go of the space that came with it.
  pick("Contracts", "Not in a folder (4)");
  await waitFor(() => expect(last()).toEqual([null, "unsorted"]));
});

test("without a chosen space, a new folder says which space it goes in", async () => {
  folders();
  folderAnswer.spaces.push({ ...folderAnswer.spaces[0]!, space: "trip", folders: [] });
  show();
  await screen.findByText("one.txt");
  pick("Folder actions", "New folder in trip");
  fireEvent.change(screen.getByLabelText("New folder in trip"), { target: { value: "Tickets" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(sent).toContainEqual({ method: "POST", path: "/api/folders", body: { space: "trip", name: "Tickets", parent_id: null } }));
});

test("a folder moves into another one, or to the top level", async () => {
  folders();
  showAt("/files?space=personal&folder=contracts");
  await screen.findByRole("button", { name: /^Contracts/ });
  pick("Folder actions", "Move");
  fireEvent.change(screen.getByLabelText("Move Contracts into"), { target: { value: "" } });
  fireEvent.click(screen.getByRole("button", { name: "Move" }));
  await waitFor(() => expect(sent).toContainEqual({ method: "PATCH", path: "/api/folders/contracts", body: { parent_id: null } }));
});

test("a menu works by keyboard, and leaves the keys of the preview alone", async () => {
  answer = () => ({ total: 2, spaces: ["personal"], files: [file("one.txt"), file("two.txt")] });
  show();
  fireEvent.click(await screen.findByRole("button", { name: "one.txt" }));
  const view = screen.getByRole("button", { name: "View" });
  view.focus();
  fireEvent.keyDown(view, { key: "ArrowDown" });
  // It starts at the current choice.
  expect(document.activeElement?.textContent).toBe("Newest");
  fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" });
  expect(document.activeElement?.textContent).toBe("Oldest");
  fireEvent.keyDown(document.activeElement!, { key: "l" });
  expect(document.activeElement?.textContent).toBe("Largest");
  fireEvent.keyDown(document.activeElement!, { key: "End" });
  fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" });
  expect(document.activeElement?.textContent).toBe("Newest");
  fireEvent.keyDown(document.activeElement!, { key: "Escape" });
  expect(screen.queryByRole("menu")).toBeNull();
  expect(document.activeElement).toBe(view);
  expect(screen.getByRole("complementary", { name: "Preview of one.txt" })).toBeDefined();
});

test("one space gives no space filter, and groups by type fold", async () => {
  answer = () => ({
    total: 2,
    spaces: ["personal"],
    space_counts: { personal: 2 },
    kind_counts: { pdf: 1, image: 1, document: 0, text: 0, other: 0 },
    files: [
      file("lease.pdf", { mime: "application/pdf", kind: "pdf" }),
      file("photo.png", { mime: "image/png", kind: "image" }),
    ],
  });
  show();
  await screen.findByText("lease.pdf");
  expect(screen.queryByRole("button", { name: "Space" })).toBeNull();
  pick("View", "Type");
  // Group headers exist for both PDFs and Images and can be folded.
  const pdfToggle = screen.getByRole("button", { name: "PDFs", expanded: true });
  fireEvent.click(pdfToggle);
  expect(screen.queryByText("lease.pdf")).toBeNull();
  expect(screen.getByText("photo.png")).toBeDefined();
});

test("switching grouping between date, space, type and nothing reorganizes rows", async () => {
  answer = () => ({
    total: 2,
    spaces: ["personal", "team"],
    space_counts: { personal: 1, team: 1 },
    kind_counts: { pdf: 1, text: 1, image: 0, document: 0, other: 0 },
    files: [
      file("lease.pdf", { space: "personal", mime: "application/pdf", kind: "pdf" }),
      file("notes.txt", { space: "team", mime: "text/plain", kind: "text" }),
    ],
  });
  show();
  await screen.findByText("lease.pdf");

  // By date to begin with, and no heading counts the files that happen to be loaded.
  expect(screen.getByRole("heading", { level: 2 }).textContent).not.toMatch(/file/);
  pick("View", "Space");
  expect(screen.getByRole("button", { name: "personal", expanded: true })).toBeDefined();
  expect(screen.getByRole("button", { name: "team", expanded: true })).toBeDefined();

  pick("View", "Type");
  expect(screen.getByRole("button", { name: "PDFs", expanded: true })).toBeDefined();
  expect(screen.getByRole("button", { name: "Text", expanded: true })).toBeDefined();

  pick("View", "Fold all");
  expect(screen.queryByText("lease.pdf")).toBeNull();
  expect(screen.queryByText("notes.txt")).toBeNull();
  pick("View", "Unfold all");
  expect(screen.getByText("lease.pdf")).toBeDefined();
  expect(screen.getByText("notes.txt")).toBeDefined();

  pick("View", "Nothing");
  expect(screen.queryByRole("button", { name: "PDFs", expanded: true })).toBeNull();
  expect(screen.getByText("lease.pdf")).toBeDefined();
  expect(screen.getByText("notes.txt")).toBeDefined();
});

test("sorted by size or name, files are not cut up by date, and size takes the place of age", async () => {
  answer = () => ({ total: 1, spaces: ["personal"], files: [file("one.txt")] });
  show();
  await screen.findByText("one.txt");
  expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(1);
  pick("View", "Largest");
  expect(screen.queryByRole("heading", { level: 2 })).toBeNull();
  expect(await screen.findByText("1 kB")).toBeDefined();
});

test("a search says where it found a file when that is not the name", async () => {
  answer = () => ({
    total: 3,
    spaces: ["personal"],
    files: [
      file("scan.png", { mime: "image/png", kind: "image", description: "Boiler serial 832", match: "description" }),
      file("invoice.pdf", { match: "tag" }),
      file("contract.pdf", { match: "text", match_page: 7 }),
    ],
  });
  show();
  await screen.findByText("scan.png");
  fireEvent.change(screen.getByLabelText("Search files"), { target: { value: "boiler" } });
  expect(await screen.findByText("Matched in description")).toBeDefined();
  expect(screen.getByText("Matched in tags")).toBeDefined();
  expect(screen.getByText("Found in the file's text, page 7")).toBeDefined();
  // The full description itself stays hidden until expanded.
  expect(screen.queryByText("Boiler serial 832")).toBeNull();
});

test("show more adds the next page to the list", async () => {
  answer = (path) =>
    path.includes("offset=0")
      ? { total: 2, spaces: ["personal"], files: [file("a.txt")] }
      : { total: 2, spaces: ["personal"], files: [file("b.txt")] };
  show();
  await screen.findByText("a.txt");
  expect(screen.getByText("Showing 1 of 2 files")).toBeDefined();
  fireEvent.click(screen.getByText("Show more"));
  await screen.findByText("b.txt");
  expect(screen.getByText("a.txt")).toBeDefined();
  expect(asked.at(-1)).toContain("offset=1");
  expect(screen.queryByText("Show more")).toBeNull();
});

test("a row the next page repeats is shown once", async () => {
  answer = (path) =>
    path.includes("offset=0")
      ? { total: 3, spaces: ["personal"], files: [file("a.txt")] }
      : { total: 3, spaces: ["personal"], files: [file("a.txt"), file("b.txt")] };
  show();
  await screen.findByText("a.txt");
  fireEvent.click(screen.getByText("Show more"));
  await screen.findByText("b.txt");
  expect(screen.getAllByText("a.txt").length).toBe(1);
});

test("a next page that arrives after a new search is dropped", async () => {
  let release: (value: unknown) => void = () => {};
  answer = (path) => {
    if (path.includes("q=new")) return { total: 1, spaces: ["personal"], files: [file("new.txt")] };
    if (path.includes("offset=0")) return { total: 2, spaces: ["personal"], files: [file("a.txt")] };
    return new Promise((resolve) => (release = resolve));
  };
  show();
  await screen.findByText("a.txt");
  fireEvent.click(screen.getByText("Show more"));
  fireEvent.change(screen.getByLabelText("Search files"), { target: { value: "new" } });
  await screen.findByText("new.txt");
  release({ total: 2, spaces: ["personal"], files: [file("b.txt")] });
  await new Promise((resolve) => setTimeout(resolve, 20));
  expect(screen.queryByText("b.txt")).toBeNull();
  expect(screen.queryByText("a.txt")).toBeNull();
});

test("an empty library points to where files come from", async () => {
  show();
  const link = await screen.findByText("Connect");
  expect(link.getAttribute("href")).toBe("/connect");
});

test("a search with no result says so and lets the user clear filters", async () => {
  show();
  await screen.findByText("Connect");
  fireEvent.change(screen.getByLabelText("Search files"), { target: { value: "zzz" } });
  expect(await screen.findByText("No files match.")).toBeDefined();
  fireEvent.click(screen.getAllByRole("button", { name: "Clear filters" })[0]!);
  expect((screen.getByLabelText("Search files") as HTMLInputElement).value).toBe("");
});

test("a failed load is shown", async () => {
  answer = () => {
    throw new FakeApiError("server_error");
  };
  show();
  expect(await screen.findByText("server_error")).toBeDefined();
});

test("helpers format sizes, names, kinds, badges and groups cleanly", () => {
  expect(sizeOf(125)).toBe("125 bytes");
  expect(sizeOf(2_400_000)).toBe("2.4 MB");
  expect(readingOf(file("a", { text_status: "partly_read", pages: 200 }))).toBe(
    "Read in part (200 pages)",
  );
  expect(readingOf(file("a", { text_status: "not_read" }))).toBe("Stored, not read");
  expect(readingOf(file("a", { text_status: "waiting" }))).toBe("Waiting to be read");

  expect(cleanFilename("/Users/wouter/docs/lease.pdf")).toBe("lease.pdf");
  expect(cleanFilename("C:\\Users\\alice\\budget.xlsx")).toBe("budget.xlsx");
  expect(
    cleanFilename(
      "0123456789abcdef0123456789abcdef-0123456789abcdef",
      "attachments/0123456789abcdef0123456789abcdef-0123456789abcdef",
    ),
  ).toBe("");

  expect(displayNameOf(file("", { mime: "application/pdf" }))).toEqual({
    text: "Untitled PDF",
    untitled: true,
  });
  expect(displayNameOf(file("docs/plan.md", { mime: "text/markdown" }))).toEqual({
    text: "plan.md",
    untitled: false,
  });

  expect(kindOf(file("budget.xlsx", { mime: "application/octet-stream" }))).toBe("document");
  expect(formatBadgeOf(file("photo.jpeg", { mime: "image/jpeg" }))).toBe("JPG");
  expect(formatBadgeOf(file("", { mime: "application/pdf" }))).toBe("PDF");

  const now = new Date("2026-12-17T12:00:00");
  expect(dateBucketOf("2026-12-17T08:00:00", now).label).toBe("Today");
  expect(dateBucketOf("2026-12-16T08:00:00", now).label).toBe("Yesterday");
  expect(dateBucketOf("2026-12-13T08:00:00", now).label).toBe("Last 7 days");
  expect(dateBucketOf("2026-12-02T08:00:00", now).label).toBe("Earlier this month");

  const grouped = groupFiles(
    [
      file("b.txt", { space: "team" }),
      file("a.pdf", { space: "personal", mime: "application/pdf", kind: "pdf" }),
    ],
    "space",
    ["personal", "team"],
    now,
  );
  expect(grouped.map((group) => group.label)).toEqual(["personal", "team"]);
});

test("a file opens in the preview panel: pictures shown, text read page by page", async () => {
  answer = (path) => {
    if (path.startsWith("/api/files/text")) {
      const page = Number(new URLSearchParams(path.split("?")[1]).get("page"));
      return { page, pages: 3, text: `Text of page ${page}` };
    }
    return {
      total: 2,
      spaces: ["personal"],
      files: [
        file("boiler.png", { mime: "image/png", kind: "image", description: "The boiler label" }),
        file("contract.pdf", { mime: "application/pdf", kind: "pdf", match: "text", match_page: 2 }),
      ],
    };
  };
  show();
  // A search hit opens on the page it was found.
  fireEvent.click(await screen.findByRole("button", { name: "contract.pdf" }));
  const panel = screen.getByRole("complementary", { name: "Preview of contract.pdf" });
  expect(await within(panel).findByText("Text of page 2")).toBeDefined();
  expect(within(panel).getByText(/page 2 of 3/)).toBeDefined();
  fireEvent.click(within(panel).getByRole("button", { name: "Next page" }));
  expect(await within(panel).findByText("Text of page 3")).toBeDefined();
  expect(within(panel).queryByRole("img")).toBeNull();

  // The arrow keys walk the list; a missing thumbnail never loads the original.
  asked = [];
  fireEvent.keyDown(window, { key: "ArrowUp" });
  const next = screen.getByRole("complementary", { name: "Preview of boiler.png" });
  expect(within(next).queryByRole("img")).toBeNull();
  expect(within(next).getByText("No preview available.")).toBeDefined();
  expect(asked).toEqual([]);

  fireEvent.keyDown(window, { key: "Escape" });
  expect(screen.queryByRole("complementary")).toBeNull();
});

test("a file with a thumbnail shows it, also for a PDF, above its text", async () => {
  answer = (path) => {
    if (path.startsWith("/api/files/text")) return { page: 1, pages: 1, text: "Page one" };
    return {
      total: 1,
      spaces: ["personal"],
      files: [file("contract.pdf", { mime: "application/pdf", kind: "pdf", thumbnail: true })],
    };
  };
  show();
  fireEvent.click(await screen.findByRole("button", { name: "contract.pdf" }));
  const panel = screen.getByRole("complementary", { name: "Preview of contract.pdf" });
  const picture = within(panel).getByRole("img");
  expect(picture.getAttribute("src")).toBe(
    "/api/files/thumbnail?space=personal&key=attachments%2Fcontract.pdf",
  );
  // The picture links to the file itself, which still opens as a download.
  expect(picture.closest("a")!.getAttribute("href")).toBe("/api/files/personal/attachments/contract.pdf");
  expect(await within(panel).findByText("Page one")).toBeDefined();
});

test("a row starts with the image itself, or an icon that says its type when pointed at", async () => {
  answer = () => ({
    total: 3,
    spaces: ["personal"],
    files: [
      file("beach.png", { mime: "image/png", kind: "image", thumbnail: true }),
      file("logo.psd", { mime: "image/vnd.adobe.photoshop", kind: "image" }),
      file("contract.pdf", { mime: "application/pdf", kind: "pdf", thumbnail: true }),
    ],
  });
  show();
  await screen.findByRole("button", { name: "beach.png" });
  const marks = [...document.querySelectorAll(".files-row .files-mark")];
  expect(marks.map((mark) => mark.getAttribute("title"))).toEqual(["PNG", "PSD", "PDF"]);
  expect(marks.map((mark) => mark.firstElementChild!.tagName.toLowerCase())).toEqual(["img", "svg", "svg"]);
  const picture = marks[0]!.querySelector("img")!;
  expect(picture.getAttribute("src")).toBe(
    "/api/files/thumbnail?space=personal&key=attachments%2Fbeach.png",
  );
  // Only what is on screen is fetched, and a picture that fails leaves the icon.
  expect(picture.getAttribute("loading")).toBe("lazy");
  fireEvent.error(picture);
  expect(marks[0]!.firstElementChild!.tagName.toLowerCase()).toBe("svg");
});

test("sheets and slides have an icon of their own among the documents", () => {
  const marks = ["a.pdf", "a.jpg", "a.docx", "a.xlsx", "a.csv", "a.pptx", "a.md", "a.zip"].map((name) =>
    markOf(file(name, { mime: "application/octet-stream" })),
  );
  expect(marks).toEqual(["pdf", "image", "document", "sheet", "sheet", "slides", "text", "other"]);
  // Without a name, the media type decides.
  expect(markOf(file("", { mime: "application/vnd.ms-excel" }))).toBe("sheet");
});

/** Answer with one artifact in "House/Contracts" and one in no folder, beside the given files. */
function withArtifacts(files: object[]) {
  folders();
  folderAnswer.spaces[0]!.unsorted_artifacts = 1;
  for (const entry of folderAnswer.spaces[0]!.folders) entry.total_artifact_count = 1;
  const made = (artifact: string, title: string, folder: object | null) => ({
    artifact, title, folder, space: "personal", artifact_kind: "html",
    description: "By day", version: 1, updated_at: "2026-12-24T07:08:29",
  });
  answer = (path) =>
    path === "/api/artifacts"
      ? { artifacts: [
          made("a", "Rent plan", { id: "contracts", name: "Contracts", path: "House/Contracts" }),
          made("b", "Loose chart", null),
        ] }
      : { total: files.length, spaces: ["personal"], files };
}

/** Render the Files view at an address. */
function showAt(address: string) {
  render(
    <MemoryRouter initialEntries={[address]}>
      <Files />
    </MemoryRouter>,
  );
}

test("an open folder lists its artifacts beside its files, each with its own count", async () => {
  withArtifacts([file("one.txt"), file("two.txt")]);
  showAt("/files?space=personal&folder=house");
  const section = await screen.findByRole("region", { name: "Artifacts in this folder" });
  const link = within(section).getByRole("link");
  expect(link.getAttribute("href")).toBe("/s/personal/artifact/a");
  expect(link.textContent).toContain("Contracts · ");
  expect(await screen.findByText("one.txt")).toBeTruthy();
  expect(screen.getByText("2 files")).toBeTruthy();
  expect(within(section).getByRole("heading").textContent).toBe("Artifacts 1");
  fireEvent.click(screen.getByRole("button", { name: "House, choose folder" }));
  expect(screen.getByLabelText("House (0)")).toBeTruthy();
  expect(screen.getByLabelText("Not in a folder (2)")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Search files"), { target: { value: "nothing like it" } });
  expect(screen.queryByText("Rent plan")).toBeNull();
});

test("the artifacts in no folder are listed too, and a folder with only artifacts is not empty", async () => {
  withArtifacts([]);
  showAt("/files?space=personal&folder=unsorted");
  expect(await screen.findByText("Loose chart")).toBeTruthy();
  expect(screen.queryByText("Rent plan")).toBeNull();
  await waitFor(() => expect(screen.getByText("0 files")).toBeTruthy());
  expect(screen.queryByText("No files match.")).toBeNull();
});

test("without a folder open, Files asks for no artifacts", async () => {
  withArtifacts([file("one.txt")]);
  showAt("/files");
  await screen.findByText("one.txt");
  expect(asked).not.toContain("/api/artifacts");
});
