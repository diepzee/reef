/**
 * The one list: it asks the server for the right search, kind, order and page,
 * shows every kind the same way, and lets a person open, tick, move and tag.
 */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import { wholeApi } from "../testApi";
import type { FolderSpace } from "../useFolders";

class FakeApiError extends Error {}

let asked: URLSearchParams[] = [];
let sent: { method: string; path: string; body: unknown }[] = [];
let spaces: FolderSpace[] = [];
let answer: (params: URLSearchParams) => unknown;
let refuse: string | null = null;

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: FakeApiError,
  apiGet: (path: string) => {
    if (path === "/api/folders") return Promise.resolve({ spaces });
    const params = new URLSearchParams(path.split("?")[1]);
    if (path.startsWith("/api/files/text")) {
      const page = Number(params.get("page"));
      return Promise.resolve({ page, pages: 3, text: `Text of page ${page}` });
    }
    if (path.startsWith("/api/tags")) return Promise.resolve({ tags: [] });
    asked.push(params);
    return new Promise((resolve) => resolve(answer(params)));
  },
  apiSend: (method: string, path: string, body: unknown) => {
    sent.push({ method, path, body });
    if (path === refuse) return Promise.reject(new FakeApiError("not allowed"));
    if (path === "/api/tags") {
      const { refs, add = [] } = body as { refs: string[]; add?: string[] };
      return Promise.resolve({ tagged: refs.map((ref) => ({ ref, tags: add })) });
    }
    return Promise.resolve({});
  },
}));

const { ItemList } = await import("./ItemList");

const WHEN = "2026-12-16T10:00:00";
const HOUSE = { id: "house", name: "House", path: "House" };
const CONTRACTS = { id: "contracts", name: "Contracts", path: "House/Contracts" };

function file(filename: string, extra: object = {}, found: object = {}) {
  return {
    kind: "file", match: null, page: null, ...found,
    file: {
      space: "personal", key: `attachments/${filename}`, filename, mime: "text/plain", size: 1200, description: "",
      added: WHEN, text_status: "read", pages: null, engram: null, dropped: false, ...extra,
    },
  };
}

function artifact(id: string, title: string, extra: object = {}, found: object = {}) {
  return {
    kind: "artifact", match: null, page: null, ...found,
    artifact: { artifact: id, space: "personal", title, artifact_kind: "html", description: "By day", version: 1, updated_at: WHEN, ...extra },
  };
}

function engram(path: string, title: string, extra: object = {}, found: object = {}) {
  return {
    kind: "engram", match: null, page: null, ...found,
    engram: { space: "personal", path, title, description: "In short", tags: [], updated: WHEN, ...extra },
  };
}

/** Answer with these things, whatever is asked. */
function holding(items: { kind: string }[], total = items.length) {
  const count = (kind: string) => items.filter((item) => item.kind === kind).length;
  return { total, kind_counts: { engram: count("engram"), artifact: count("artifact"), file: count("file") }, items };
}

function show(address = "/", props: Partial<Parameters<typeof ItemList>[0]> = {}) {
  render(
    <MemoryRouter initialEntries={[address]}>
      <ItemList what="everything" empty={<p>Nothing here yet.</p>} {...props} />
    </MemoryRouter>,
  );
}

const names = () => [...document.querySelectorAll(".item-name")].map((name) => name.textContent);
const row = (name: string) => screen.getByTitle(name).closest("li")!;
const last = () => Object.fromEntries(asked.at(-1)!);

beforeEach(() => {
  asked = [];
  sent = [];
  refuse = null;
  const counts = { file_count: 0, total_file_count: 0, artifact_count: 0, total_artifact_count: 0 };
  spaces = [{
    space: "personal", writable: true, total_files: 2, unsorted_files: 2, total_artifacts: 1, unsorted_artifacts: 1,
    folders: [
      { ...HOUSE, parent_id: null, depth: 1, ...counts },
      { ...CONTRACTS, parent_id: "house", depth: 2, ...counts },
    ],
  }];
  answer = () => holding([file("one.txt"), engram("plan.md", "Plan"), artifact("a1", "Costs"), file("two.txt")]);
});

afterEach(cleanup);

test("every kind stands in one list, and says what it is and where it leads", async () => {
  show();
  await screen.findByTitle("one.txt");
  expect(names()).toEqual(["File: one.txt", "Engram: Plan", "Artifact: Costs", "File: two.txt"]);
  expect(screen.getByTitle("Plan").getAttribute("href")).toBe("/s/personal/engram/plan.md");
  expect(screen.getByTitle("Costs").getAttribute("href")).toBe("/s/personal/artifact/a1");
  expect(row("one.txt").textContent).toContain("TXT · 1 kB");
  expect(row("Plan").textContent).toContain("In short");
  expect(row("Costs").textContent).toContain("Web page · By day");
  expect(last()).toEqual({ limit: "50", offset: "0", sort: "newest" });
});

test("a kind narrows the list, and each says how many there are", async () => {
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Files 2" }));
  await waitFor(() => expect(last().kind).toBe("file"));
  expect(screen.getByRole("button", { name: "Files 2" }).getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByRole("button", { name: "All 4" }).getAttribute("aria-pressed")).toBe("false");
  fireEvent.click(screen.getByRole("button", { name: "All 4" }));
  await waitFor(() => expect(last().kind).toBeUndefined());
});

test("space, folder and order go to the server", async () => {
  show("/", { space: "personal", folder: "house", openedPath: "House" });
  fireEvent.click(await screen.findByRole("button", { name: /^Newest first/ }));
  fireEvent.click(screen.getByLabelText("By name"));
  await waitFor(() => expect(last()).toEqual({ limit: "50", offset: "0", sort: "name", space: "personal", folder: "house" }));
});

test("typing searches after a pause, once for the whole word", async () => {
  show();
  await screen.findByTitle("one.txt");
  for (const value of ["b", "bo", " boiler "]) fireEvent.change(screen.getByRole("searchbox"), { target: { value } });
  await waitFor(() => expect(last().q).toBe("boiler"));
  expect(asked).toHaveLength(2);
  expect(await screen.findByText("Best match first")).toBeTruthy();
  expect(screen.getByRole<HTMLInputElement>("searchbox").value).toBe(" boiler ");
});

test("an address can hold the search and the kind", async () => {
  show("/?q=%23car&kind=file");
  await screen.findByTitle("one.txt");
  expect(last()).toMatchObject({ q: "#car", kind: "file" });
  expect(asked).toHaveLength(1);
  expect(screen.getByRole<HTMLInputElement>("searchbox").value).toBe("#car");
});

test("a search says where it found something when that is not the name", async () => {
  answer = () => holding([
    engram("house/boiler.md", "Heating", {}, { match: "path" }),
    file("scan.png", { description: "The boiler label" }, { match: "description" }),
    file("contract.pdf", {}, { match: "text", page: 7 }),
    artifact("a1", "Costs", {}, { match: "text" }),
    file("bill.pdf", { tags: ["a", "b", "boiler"] }, { match: "tag" }),
  ]);
  show("/?q=boiler");
  await screen.findByTitle("Heating");
  expect(row("Heating").textContent).toContain("house/boiler.md");
  expect(row("scan.png").textContent).toContain("The boiler label");
  expect(row("contract.pdf").textContent).toContain("Found in the text, page 7");
  expect(row("Costs").textContent).toContain("Found in the text");
  // All tags, so the one that was found is among them.
  expect(within(row("bill.pdf")).getByRole("link", { name: "boiler" })).toBeTruthy();
});

test("the space is named only where the list covers them all, the folder only where it is not open", async () => {
  answer = () => holding([file("one.txt", { folder: HOUSE }), file("two.txt", { folder: CONTRACTS })]);
  const where = (name: string) => row(name).querySelector(".item-meta")!.textContent;
  show();
  await screen.findByTitle("one.txt");
  expect(where("one.txt")).toStartWith("Housepersonal");
  cleanup();
  show("/", { space: "personal", folder: "house", openedPath: "House" });
  await screen.findByTitle("one.txt");
  expect(where("one.txt")).not.toContain("House");
  expect(where("two.txt")).toStartWith("Contracts");
  expect(where("two.txt")).not.toContain("personal");
});

test("show more adds the next page, and a row it repeats is shown once", async () => {
  answer = (params) =>
    params.get("offset") === "0" ? holding([file("a.txt")], 3) : holding([file("a.txt"), file("b.txt"), file("c.txt")], 3);
  show();
  await screen.findByTitle("a.txt");
  expect(screen.getByText("Showing 1 of 3")).toBeTruthy();
  fireEvent.click(screen.getByText("Show more"));
  await screen.findByTitle("b.txt");
  expect(last().offset).toBe("1");
  expect(names()).toEqual(["File: a.txt", "File: b.txt", "File: c.txt"]);
  expect(screen.queryByText("Show more")).toBeNull();
});

test("a next page that arrives after a new search is dropped", async () => {
  let release: (value: unknown) => void = () => {};
  answer = (params) => {
    if (params.get("q") === "new") return holding([file("new.txt")]);
    if (params.get("offset") === "0") return holding([file("a.txt")], 2);
    return new Promise((resolve) => (release = resolve));
  };
  show();
  await screen.findByTitle("a.txt");
  fireEvent.click(screen.getByText("Show more"));
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "new" } });
  await screen.findByTitle("new.txt");
  release(holding([file("b.txt")], 2));
  await new Promise((resolve) => setTimeout(resolve, 20));
  expect(names()).toEqual(["File: new.txt"]);
});

test("nothing at all, nothing found and a failure each say so", async () => {
  answer = () => holding([]);
  show();
  expect(await screen.findByText("Nothing here yet.")).toBeTruthy();
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "zzz" } });
  expect(await screen.findByText("Nothing in your spaces matches this.")).toBeTruthy();
  cleanup();
  answer = () => {
    throw new FakeApiError("server_error");
  };
  show();
  expect(await screen.findByText("server_error")).toBeTruthy();
});

test("engrams, files and artifacts move in one atomic selection", async () => {
  show();
  fireEvent.click(await screen.findByLabelText("Select one.txt"));
  fireEvent.click(screen.getByLabelText("Select Costs"));
  fireEvent.click(screen.getByLabelText("Select Plan"));
  expect(screen.getByText("3 selected")).toBeTruthy();
  fireEvent.click(screen.getByText("Move to…"));
  fireEvent.change(screen.getByLabelText("Destination folder"), { target: { value: "contracts" } });
  const loads = asked.length;
  fireEvent.click(screen.getByRole("button", { name: "Move" }));
  await waitFor(() => expect(screen.queryByText("3 selected") === null).toBe(true));
  expect(sent).toEqual([
    { method: "POST", path: "/api/items/move", body: { refs: ["personal/file/attachments/one.txt", "personal/plan.md", "personal/artifact/a1"], folder_id: "contracts" } },
  ]);
  await waitFor(() => expect(asked).toHaveLength(loads + 1));
});

test("a move that is refused says why, keeps the choice and loads what did move", async () => {
  refuse = "/api/items/move";
  show();
  fireEvent.click(await screen.findByLabelText("Select one.txt"));
  fireEvent.click(screen.getByLabelText("Select Costs"));
  fireEvent.click(screen.getByText("Move to…"));
  fireEvent.change(screen.getByLabelText("Destination folder"), { target: { value: "house" } });
  const loads = asked.length;
  fireEvent.click(screen.getByRole("button", { name: "Move" }));
  expect((await screen.findByRole("alert")).textContent).toBe("not allowed");
  await waitFor(() => expect(asked).toHaveLength(loads + 1));
  expect(screen.getByLabelText<HTMLInputElement>("Select Costs").checked).toBe(true);
});

test("several are tagged at once, and the list shows it without loading again", async () => {
  show();
  fireEvent.click(await screen.findByLabelText("Select one.txt"));
  fireEvent.click(screen.getByLabelText("Select Costs"));
  fireEvent.click(screen.getByText("Tag…"));
  fireEvent.change(screen.getByLabelText("Tag"), { target: { value: "car" } });
  const loads = asked.length;
  fireEvent.click(screen.getByRole("button", { name: "Add tag" }));
  const links = await screen.findAllByRole("link", { name: "car" });
  expect(links.map((link) => link.getAttribute("href"))).toEqual(["/?q=%23car", "/?q=%23car"]);
  expect(sent).toEqual([
    { method: "POST", path: "/api/tags", body: { refs: ["personal/file/attachments/one.txt", "personal/artifact/a1"], add: ["car"] } },
  ]);
  expect(asked).toHaveLength(loads);
  expect(screen.queryByText("2 selected")).toBeNull();
});

test("after a file loses a tag, a list that was searched loads again", async () => {
  answer = () => holding([file("one.txt", { tags: ["car"] })]);
  /** Take the tag off through the tick boxes. */
  const untag = async () => {
    fireEvent.click(await screen.findByLabelText("Select one.txt"));
    fireEvent.click(screen.getByText("Tag…"));
    fireEvent.change(screen.getByLabelText("Tag"), { target: { value: "car" } });
    fireEvent.click(screen.getByRole("button", { name: "Remove tag" }));
    await waitFor(() => expect(screen.queryByLabelText("Tag") === null).toBe(true));
  };
  show("/?q=%23car");
  await untag();
  await waitFor(() => expect(asked).toHaveLength(2));
  cleanup();
  asked = [];
  show();
  await untag();
  expect(asked).toHaveLength(1);
});

test("unticking everything puts the form away, and another search lets go of the choice", async () => {
  show();
  fireEvent.click(await screen.findByLabelText("Select one.txt"));
  fireEvent.click(screen.getByText("Tag…"));
  fireEvent.click(screen.getByLabelText("Select one.txt"));
  fireEvent.click(screen.getByLabelText("Select two.txt"));
  expect(screen.queryByLabelText("Tag")).toBeNull();
  expect(screen.getByText("Move to…")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Files 2" }));
  await waitFor(() => expect(screen.queryByText("1 selected") === null).toBe(true));
});

test("a dragged row carries itself, or everything ticked", async () => {
  show();
  await screen.findByLabelText("Select one.txt");
  const carried: unknown[] = [];
  const dataTransfer = { setData: (type: string, value: string) => carried.push([type, JSON.parse(value)]) };
  fireEvent.dragStart(row("one.txt"), { dataTransfer });
  fireEvent.click(screen.getByLabelText("Select one.txt"));
  fireEvent.click(screen.getByLabelText("Select Costs"));
  fireEvent.dragStart(row("one.txt"), { dataTransfer });
  expect(carried).toEqual([
    ["application/reef-items", { refs: ["personal/file/attachments/one.txt"] }],
    ["application/reef-items", { refs: ["personal/file/attachments/one.txt", "personal/artifact/a1"] }],
  ]);
  expect(row("Plan").getAttribute("draggable")).toBe("true");
  // Dropped nowhere, the choice stays; dropped on a folder, it is done.
  fireEvent.dragEnd(row("one.txt"), { dataTransfer: { dropEffect: "none" } });
  expect(screen.getByText("2 selected")).toBeTruthy();
  fireEvent.dragEnd(row("one.txt"), { dataTransfer: { dropEffect: "move" } });
  expect(screen.queryByText("2 selected")).toBeNull();
});

test("who may only read opens things but ticks, moves and tags nothing", async () => {
  spaces[0]!.writable = false;
  show();
  fireEvent.click(await screen.findByTitle("one.txt"));
  expect(screen.getByRole("complementary", { name: "Preview of one.txt" })).toBeTruthy();
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(document.querySelector("[draggable=true]")).toBeNull();
  expect(screen.queryByText("Move to…")).toBeNull();
  expect(screen.queryByLabelText("Add a tag")).toBeNull();
});

test("a file opens beside the list, on the page the search found", async () => {
  answer = () => holding([
    file("contract.pdf", {
      mime: "application/pdf", kind: "pdf", thumbnail: true, description: "The signed lease",
      engram: { path: "contracts/lease.md", title: "Lease" },
    }, { match: "text", page: 2 }),
  ]);
  show("/?q=rent");
  const name = await screen.findByTitle("contract.pdf");
  expect(name.getAttribute("aria-expanded")).toBe("false");
  fireEvent.click(name);
  expect(name.getAttribute("aria-expanded")).toBe("true");
  const panel = within(screen.getByRole("complementary", { name: "Preview of contract.pdf" }));
  expect(await panel.findByText("Text of page 2")).toBeTruthy();
  fireEvent.click(panel.getByRole("button", { name: "Next page" }));
  expect(await panel.findByText("Text of page 3")).toBeTruthy();
  expect(panel.getByText("The signed lease")).toBeTruthy();
  expect(panel.getByText("Lease").getAttribute("href")).toBe("/s/personal/engram/contracts/lease.md");
  expect(panel.getByText("Open file").getAttribute("href")).toBe("/api/files/personal/attachments/contract.pdf");
  // The small picture, which leads to the file itself.
  const picture = panel.getByRole("img");
  expect(picture.getAttribute("src")).toBe("/api/files/thumbnail?space=personal&key=attachments%2Fcontract.pdf");
  expect(picture.closest("a")!.getAttribute("href")).toBe("/api/files/personal/attachments/contract.pdf");
  fireEvent.click(name);
  expect(screen.queryByRole("complementary")).toBeNull();
});

test("the arrow keys walk the files past other kinds, and Escape closes", async () => {
  show();
  fireEvent.click(await screen.findByTitle("one.txt"));
  fireEvent.keyDown(window, { key: "ArrowDown" });
  expect(screen.getByRole("complementary", { name: "Preview of two.txt" })).toBeTruthy();
  fireEvent.keyDown(window, { key: "ArrowDown" });
  fireEvent.keyDown(window, { key: "ArrowUp" });
  expect(screen.getByRole("complementary", { name: "Preview of one.txt" })).toBeTruthy();
  // In the search box the keys belong to the box.
  fireEvent.keyDown(screen.getByRole("searchbox"), { key: "ArrowDown" });
  expect(screen.getByRole("complementary", { name: "Preview of one.txt" })).toBeTruthy();
  fireEvent.keyDown(window, { key: "Escape" });
  expect(screen.queryByRole("complementary")).toBeNull();
});

test("a menu works by keyboard, and leaves the keys of the preview alone", async () => {
  show();
  fireEvent.click(await screen.findByTitle("one.txt"));
  const order = screen.getByRole("button", { name: /^Newest first/ });
  order.focus();
  fireEvent.keyDown(order, { key: "ArrowDown" });
  // It starts at the current choice.
  expect(document.activeElement?.textContent).toBe("Newest first");
  fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" });
  expect(document.activeElement?.textContent).toBe("Oldest first");
  fireEvent.keyDown(document.activeElement!, { key: "b" });
  expect(document.activeElement?.textContent).toBe("By name");
  fireEvent.keyDown(document.activeElement!, { key: "Escape" });
  expect(screen.queryByRole("menu")).toBeNull();
  expect(document.activeElement).toBe(order);
  expect(screen.getByRole("complementary", { name: "Preview of one.txt" })).toBeTruthy();
});

test("a file is tagged and moved from its preview", async () => {
  show();
  fireEvent.click(await screen.findByTitle("one.txt"));
  const panel = within(screen.getByRole("complementary"));
  fireEvent.change(panel.getByLabelText("Add a tag"), { target: { value: "car" } });
  fireEvent.click(panel.getByRole("button", { name: "Add" }));
  // In the preview and in its row.
  expect(await screen.findAllByRole("link", { name: "car" })).toHaveLength(2);
  fireEvent.click(panel.getByText("Move to…"));
  expect(screen.getByLabelText("Destination folder")).toBeTruthy();
  expect(screen.queryByRole("complementary")).toBeNull();
});

test("a file that came without a name or description shows neither its key nor a repeat", async () => {
  const key = "0123456789abcdef0123456789abcdef-0123456789abcdef";
  answer = () => holding([
    file("", { key: `attachments/${key}`, mime: "image/png", kind: "image" }),
    file("/Users/someone/Desktop/receipt.pdf", { mime: "application/pdf", kind: "pdf" }),
    file("a.txt", { dropped: true, description: "Jumpstart source file: a.txt" }),
  ]);
  show();
  await screen.findByTitle("Untitled image");
  expect(names()).toEqual(["File: Untitled image", "File: receipt.pdf", "File: a.txt"]);
  expect(document.body.textContent).not.toContain(key);
  expect(document.body.textContent).not.toContain("Jumpstart");
  fireEvent.click(screen.getByTitle("a.txt"));
  expect(screen.getByText("Added from a file drop.")).toBeTruthy();
});

test("a row starts with the image itself, or an icon that says its type when pointed at", async () => {
  answer = () => holding([
    file("beach.png", { mime: "image/png", kind: "image", thumbnail: true }),
    file("logo.psd", { mime: "image/vnd.adobe.photoshop", kind: "image" }),
    file("contract.pdf", { mime: "application/pdf", kind: "pdf", thumbnail: true }),
  ]);
  show();
  await screen.findByTitle("beach.png");
  const marks = [...document.querySelectorAll(".item .files-mark")];
  expect(marks.map((mark) => mark.getAttribute("title"))).toEqual(["PNG", "PSD", "PDF"]);
  expect(marks.map((mark) => mark.firstElementChild!.tagName.toLowerCase())).toEqual(["img", "svg", "svg"]);
  const picture = marks[0]!.querySelector("img")!;
  // Only what is on screen is fetched, and a picture that fails leaves the icon.
  expect(picture.getAttribute("loading")).toBe("lazy");
  fireEvent.error(picture);
  expect(marks[0]!.firstElementChild!.tagName.toLowerCase()).toBe("svg");
});

test("another search starts clean: no old problem, no preview, and no word of an empty list too early", async () => {
  refuse = "/api/items/move";
  show();
  fireEvent.click(await screen.findByLabelText("Select one.txt"));
  fireEvent.click(screen.getByText("Move to…"));
  fireEvent.change(screen.getByLabelText("Destination folder"), { target: { value: "house" } });
  fireEvent.click(screen.getByRole("button", { name: "Move" }));
  await screen.findByRole("alert");
  fireEvent.click(screen.getByTitle("two.txt"));
  answer = () => holding([]);
  fireEvent.click(screen.getByRole("button", { name: /^Engrams/ }));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.queryByRole("complementary")).toBeNull();
  await screen.findByText("Nothing in your spaces matches this.");
  let release: (value: unknown) => void = () => {};
  answer = () => new Promise((resolve) => (release = resolve));
  fireEvent.click(screen.getByRole("button", { name: /^All/ }));
  expect(screen.queryByText("Nothing here yet.")).toBeNull();
  release(holding([file("one.txt")]));
  expect(await screen.findByTitle("one.txt")).toBeTruthy();
});

const { FolderExpansion } = await import("./FolderState");
const { MeContext } = await import("../useMe");

function Browser({ account = "alice", space = "personal" }: { account?: string; space?: string }) {
  return <MeContext.Provider value={{ me: { person_id: account } as import("../types").Me, setAvatar() {} }}>
    <FolderExpansion space={space}><ItemList space={space} tree={spaces[0]} what="personal" empty={<p>Nothing here.</p>} /></FolderExpansion>
  </MeContext.Provider>;
}
function showBrowser() {
  localStorage.clear();
  answer = (params) => holding(params.get("folder") === "contracts" ? [file("lease.txt", { folder: CONTRACTS })]
    : params.get("folder") === "house" ? [file("house.txt", { folder: HOUSE })] : [file("loose.txt")]);
  return render(<MemoryRouter><Browser /></MemoryRouter>);
}

test("folders lazily load direct members; closing clears hidden selections and reopening restores subfolders", async () => {
  showBrowser();
  await screen.findByTitle("loose.txt");
  expect(asked.map((p) => p.get("folder"))).toEqual([null]);
  expect(last().scope).toBe("direct");
  const house = screen.getByRole("button", { name: /^House, 0/ });
  fireEvent.click(house);
  await screen.findByTitle("house.txt");
  expect(screen.queryByTitle("lease.txt")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /^Contracts, 0/ }));
  await screen.findByTitle("lease.txt");
  fireEvent.click(within(row("lease.txt")).getByRole("checkbox"));
  expect(screen.getByText("1 selected")).toBeTruthy();
  fireEvent.click(house);
  expect(screen.queryByText("1 selected")).toBeNull();
  expect(screen.queryByTitle("house.txt")).toBeNull();
  fireEvent.click(house);
  await screen.findByTitle("lease.txt");
  expect(screen.queryByText("1 selected")).toBeNull();
  expect(asked.every((p) => p.get("scope") === "direct")).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Collapse all" }));
  expect(house.getAttribute("aria-expanded")).toBe("false");
  expect(localStorage.getItem("reef:folder-expansion:alice:personal")).toBe("[]");
});

test("expansion belongs to one account and space, survives remount, and tolerates corrupt storage", async () => {
  const view = showBrowser();
  fireEvent.click(await screen.findByRole("button", { name: /^House, 0/ }));
  await screen.findByTitle("house.txt");
  const rerender = (account: string, space = "personal") => view.rerender(<MemoryRouter><Browser account={account} space={space} /></MemoryRouter>);
  rerender("bob");
  expect(screen.getByRole("button", { name: /^House, 0/ }).getAttribute("aria-expanded")).toBe("false");
  rerender("alice");
  await screen.findByTitle("house.txt");
  rerender("alice", "shared");
  expect(screen.getByRole("button", { name: /^House, 0/ }).getAttribute("aria-expanded")).toBe("false");
  localStorage.setItem("reef:folder-expansion:broken:personal", "not json");
  rerender("broken");
  expect(screen.getByRole("button", { name: /^House, 0/ }).getAttribute("aria-expanded")).toBe("false");
});

test("only one file preview owns the keyboard across expanded branches", async () => {
  showBrowser();
  fireEvent.click(await screen.findByRole("button", { name: /^House, 0/ }));
  fireEvent.click(await screen.findByTitle("house.txt"));
  await screen.findByText("Text of page 1");
  fireEvent.click(screen.getByTitle("loose.txt"));
  await waitFor(() => expect(document.querySelectorAll("#file-preview")).toHaveLength(1));
  expect(document.querySelector("#file-preview")!.textContent).toContain("loose.txt");
  fireEvent.keyDown(window, { key: "Escape" });
  expect(document.querySelector("#file-preview")).toBeNull();
});

test("a failed branch retries in place without closing neighbouring folders", async () => {
  showBrowser();
  const normal = answer;
  answer = (params) => params.get("folder") === "contracts" ? Promise.reject(new FakeApiError("Temporarily offline")) : normal(params);
  fireEvent.click(await screen.findByRole("button", { name: /^House, 0/ }));
  fireEvent.click(await screen.findByRole("button", { name: /^Contracts, 0/ }));
  expect((await screen.findByRole("alert")).textContent).toContain("Temporarily offline");
  answer = normal;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByTitle("lease.txt");
  expect(screen.getByTitle("house.txt")).toBeTruthy();
});

test("search is flat and restores open branches when cleared", async () => {
  showBrowser();
  fireEvent.click(await screen.findByRole("button", { name: /^House, 0/ }));
  await screen.findByTitle("house.txt");
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "lease" } });
  await waitFor(() => expect(last().q).toBe("lease"));
  expect(last().scope).toBeUndefined();
  expect(screen.queryByRole("button", { name: /^House, 0/ })).toBeNull();
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "" } });
  await screen.findByTitle("house.txt");
  expect(screen.getByRole("button", { name: /^House, 0/ }).getAttribute("aria-expanded")).toBe("true");
});
