/**
 * The file library lists what the server returns and asks it the right
 * questions: the search words, the chosen space, and the next page.
 */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

class FakeApiError extends Error {}

let asked: string[] = [];
let answer: (path: string) => unknown = () => ({ total: 0, spaces: [], files: [] });

// A mock of `../api` replaces the module for the whole run, so it carries
// the whole surface even though this view only reads.
mock.module("../api", () => ({
  ApiError: FakeApiError,
  apiGet: (path: string) => {
    asked.push(path);
    try {
      return Promise.resolve(answer(path));
    } catch (problem) {
      return Promise.reject(problem);
    }
  },
  apiSend: () => Promise.resolve({}),
  apiDownload: () => Promise.resolve(),
}));

const { default: Files, sizeOf, readingOf } = await import("./Files");

function file(name: string, extra: object = {}) {
  return {
    space: "personal",
    key: `ab/${name}`,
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

function show() {
  render(
    <MemoryRouter>
      <Files />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  asked = [];
  answer = () => ({ total: 0, spaces: [], files: [] });
});

afterEach(cleanup);

test("a file shows its name, its facts and where it belongs", async () => {
  answer = () => ({
    total: 1,
    spaces: ["personal"],
    files: [
      file("lease 2026.pdf", {
        description: "The signed lease",
        engram: { path: "contracts/lease.md", title: "Lease" },
      }),
    ],
  });
  show();
  const link = await screen.findByText("lease 2026.pdf");
  expect(link.getAttribute("href")).toBe("/api/files/personal/ab/lease%202026.pdf");
  expect(screen.getByText("The signed lease")).toBeDefined();
  expect(screen.getByText("Lease").getAttribute("href")).toBe(
    "/s/personal/engram/contracts/lease.md",
  );
  expect(screen.getByText("1 kB")).toBeDefined();
  expect(screen.getByText("Read")).toBeDefined();
  expect(screen.getByText("1 file")).toBeDefined();
});

test("a dropped file does not repeat its name as a description", async () => {
  answer = () => ({
    total: 1,
    spaces: ["personal"],
    files: [file("a.txt", { dropped: true, description: "Jumpstart source file: a.txt" })],
  });
  show();
  await screen.findByText("a.txt");
  expect(screen.queryByText(/Jumpstart source file/)).toBeNull();
});

test("the search words and the chosen space go to the server", async () => {
  answer = () => ({ total: 1, spaces: ["personal", "trip"], files: [file("a.txt")] });
  show();
  await screen.findByText("a.txt");
  fireEvent.change(screen.getByLabelText("Search files"), { target: { value: " lease " } });
  fireEvent.change(screen.getByLabelText("Space"), { target: { value: "trip" } });
  await waitFor(() => {
    const last = new URLSearchParams(asked.at(-1)!.split("?")[1]);
    expect(last.get("q")).toBe("lease");
    expect(last.get("space")).toBe("trip");
    expect(last.get("offset")).toBe("0");
  });
});

test("one space gives no space filter", async () => {
  answer = () => ({ total: 1, spaces: ["personal"], files: [file("a.txt")] });
  show();
  await screen.findByText("a.txt");
  expect(screen.queryByLabelText("Space")).toBeNull();
});

test("show more adds the next page to the list", async () => {
  answer = (path) =>
    path.includes("offset=0")
      ? { total: 2, spaces: ["personal"], files: [file("a.txt")] }
      : { total: 2, spaces: ["personal"], files: [file("b.txt")] };
  show();
  await screen.findByText("a.txt");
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

test("a search with no result says so", async () => {
  show();
  await screen.findByText("Connect");
  fireEvent.change(screen.getByLabelText("Search files"), { target: { value: "zzz" } });
  expect(await screen.findByText("No files match.")).toBeDefined();
});

test("a failed load is shown", async () => {
  answer = () => {
    throw new FakeApiError("server_error");
  };
  show();
  expect(await screen.findByText("server_error")).toBeDefined();
});

test("sizes and reading states read as words", () => {
  expect(sizeOf(125)).toBe("125 bytes");
  expect(sizeOf(2_400_000)).toBe("2.4 MB");
  expect(readingOf(file("a", { text_status: "partly_read", pages: 200 }))).toBe(
    "Read in part (200 pages)",
  );
  expect(readingOf(file("a", { text_status: "not_read" }))).toBe("Stored, not read");
  expect(readingOf(file("a", { text_status: "waiting" }))).toBe("Waiting to be read");
});
