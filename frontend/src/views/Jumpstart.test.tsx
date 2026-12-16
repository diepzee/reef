/** Progress polling and independent upload failures on the small drop area. */
import { afterEach, beforeEach, expect, mock, spyOn, test } from "bun:test";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const originalFetch = globalThis.fetch;
let state: any;
let polls: number;
let scheduled: Array<() => void>;
let timer: ReturnType<typeof spyOn>;

// Other test files replace ../api for the whole Bun run. Own the complete
// mock before importing this component, as the other view tests do.
mock.module("../api", () => ({
  ApiError: class extends Error {},
  apiDownload: async () => {},
  apiGet: async () => {
    polls++;
    return structuredClone(state);
  },
  apiSend: async (_method: string, _path: string, body: { files: Array<{ name: string; mime: string; size: number }> }) => {
    const batch = { id: "batch", label: "Jumpstart fixture", files: body.files.map((file, item) => ({ ...file, item, state: "waiting", reason: "Waiting for upload", ref: null })) };
    state = { ...state, batches: [batch] };
    return structuredClone(batch);
  },
}));

const { default: Jumpstart } = await import("./Jumpstart");

beforeEach(() => {
  state = { enabled: true, reading_enabled: true, max_files: 50, max_bytes: 7_000_000, pages_per_file: 3, batches: [] };
  polls = 0;
  scheduled = [];
  const originalTimer = window.setTimeout.bind(window);
  timer = spyOn(window, "setTimeout").mockImplementation(((handler: () => void, delay?: number) => {
    if (delay === 2000) { scheduled.push(handler); return 98765; }
    return originalTimer(handler, delay);
  }) as typeof window.setTimeout);
  globalThis.fetch = (async (_path, _init) => Response.json({ detail: "Upload refused" }, { status: 400 })) as typeof fetch;
});

afterEach(() => { cleanup(); timer.mockRestore(); globalThis.fetch = originalFetch; });

test("an idle list schedules no polling", async () => {
  render(<Jumpstart />);
  await screen.findByText("Start with your own files");
  expect(polls).toBe(1);
  expect(scheduled).toHaveLength(0);
});

test("polling stops when the last waiting file is read", async () => {
  state.batches = [{ id: "batch", label: "Drop", files: [{ item: 0, name: "a.txt", state: "waiting", reason: "Waiting", ref: "personal/file/a" }] }];
  render(<Jumpstart />);
  await screen.findByText("Waiting to be read");
  await waitFor(() => expect(scheduled).toHaveLength(1));
  state.batches[0].files[0] = { ...state.batches[0].files[0], state: "read", reason: "Read" };
  await act(async () => { scheduled.shift()!(); });
  await screen.findByText("Read");
  expect(polls).toBe(2);
  expect(scheduled).toHaveLength(0);
});

test("each failed upload stays visible", async () => {
  render(<Jumpstart />);
  await screen.findByText("Start with your own files");
  fireEvent.change(screen.getByLabelText("Choose files"), { target: { files: [new File(["a"], "a.txt"), new File(["b"], "b.txt")] } });
  await waitFor(() => expect(screen.queryByRole("status")).toBeNull());
  await screen.findByText("b.txt was not uploaded. Upload refused");
  expect(screen.getByText("a.txt was not uploaded. Upload refused")).toBeDefined();
});

test("the upload limit comes from the server", async () => {
  render(<Jumpstart />);
  await screen.findByText(/7 MB each/);
});

test("an unuploaded manifest slot does not poll", async () => {
  state.batches = [{ id: "batch", label: "Drop", files: [{ item: 0, name: "a.txt", state: "waiting", reason: "Waiting for upload", ref: null }] }];
  render(<Jumpstart />);
  await screen.findByText("Not uploaded");
  expect(scheduled).toHaveLength(0);
});

test("a stored file does not poll while reading is disabled", async () => {
  state.reading_enabled = false;
  state.batches = [{ id: "batch", label: "Drop", files: [{ item: 0, name: "a.txt", state: "waiting", reason: "File reading is disabled", ref: "personal/file/a" }] }];
  render(<Jumpstart />);
  await screen.findByText("Reading is switched off");
  expect(scheduled).toHaveLength(0);
});

test("the copied message lists the stored files, the page shows only the request", async () => {
  state.batches = [{ id: "batch", label: "Drop", files: [
    { item: 0, name: "a.txt", state: "read", reason: "Read", ref: "personal/file/a" },
    { item: 1, name: "b.zip", state: "not_read", reason: "Not readable (ZIP)", ref: "personal/file/b" },
    { item: 2, name: "c.pdf", state: "refused", reason: "Larger than 7 MB", ref: null },
  ] }];
  let copied = "";
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: async (text: string) => { copied = text; } } });
  render(<Jumpstart />);
  await screen.findByText("3 files · 1 read · 1 stored but not read · 1 not stored");
  expect(screen.getByText("ZIP files cannot be read yet")).toBeDefined();
  expect(screen.getByText("Larger than 7 MB")).toBeDefined();
  fireEvent.click(screen.getByText("Copy message"));
  await screen.findByText("Copied");
  expect(copied).toContain("- a.txt: personal/file/a");
  expect(copied).toContain("- b.zip: personal/file/b");
  expect(copied).not.toContain("c.pdf");
  expect(screen.queryByText(/personal\/file\/a/)).toBeNull();
});

test("hidden system files of a folder are left out", async () => {
  render(<Jumpstart />);
  await screen.findByText("Start with your own files");
  fireEvent.change(screen.getByLabelText("Choose a folder"), { target: { files: [new File(["x"], ".DS_Store"), new File(["a"], "a.txt")] } });
  await screen.findByText("a.txt was not uploaded. Upload refused");
  expect(screen.queryByText(/DS_Store/)).toBeNull();
});

test("files dropped anywhere on the page are uploaded", async () => {
  render(<Jumpstart />);
  await screen.findByText("Start with your own files");
  const transfer = { types: ["Files"], files: [new File(["a"], "a.txt")], items: [] };
  fireEvent.dragEnter(window, { dataTransfer: transfer });
  await screen.findByText(/Drop to add your files/);
  fireEvent.drop(window, { dataTransfer: transfer });
  await screen.findByText("a.txt was not uploaded. Upload refused");
  expect(screen.queryByText(/Drop to add your files/)).toBeNull();
});

test("dragged text does not open the drop overlay", async () => {
  render(<Jumpstart />);
  await screen.findByText("Start with your own files");
  fireEvent.dragEnter(window, { dataTransfer: { types: ["text/plain"], files: [], items: [] } });
  expect(screen.queryByText(/Drop to add your files/)).toBeNull();
});
