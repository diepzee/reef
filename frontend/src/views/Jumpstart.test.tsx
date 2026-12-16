/** Progress polling and independent upload failures on the small drop area. */
import { afterEach, beforeEach, expect, spyOn, test } from "bun:test";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import Jumpstart from "./Jumpstart";

const originalFetch = globalThis.fetch;
let state: any;
let polls: number;
let scheduled: Array<() => void>;
let timer: ReturnType<typeof spyOn>;

beforeEach(() => {
  state = { enabled: true, max_files: 50, max_bytes: 7_000_000, pages_per_file: 3, batches: [] };
  polls = 0;
  scheduled = [];
  const originalTimer = window.setTimeout.bind(window);
  timer = spyOn(window, "setTimeout").mockImplementation(((handler: () => void, delay?: number) => {
    if (delay === 2000) { scheduled.push(handler); return 98765; }
    return originalTimer(handler, delay);
  }) as typeof window.setTimeout);
  globalThis.fetch = (async (_path, init) => {
    if (init?.method === "POST") {
      const { files } = JSON.parse(String(init.body));
      const batch = { id: "batch", label: "Jumpstart fixture", files: files.map((file: any, item: number) => ({ ...file, item, state: "waiting", reason: "Waiting for upload", ref: null })) };
      state = { ...state, batches: [batch] };
      return Response.json(batch);
    }
    if (init?.method === "PUT") return Response.json({ detail: "Upload refused" }, { status: 400 });
    polls++;
    return Response.json(state);
  }) as typeof fetch;
});

afterEach(() => { cleanup(); timer.mockRestore(); globalThis.fetch = originalFetch; });

test("an idle list schedules no polling", async () => {
  render(<Jumpstart />);
  await screen.findByText("Start with your files");
  expect(polls).toBe(1);
  expect(scheduled).toHaveLength(0);
});

test("polling stops when the last waiting file is read", async () => {
  state.batches = [{ id: "batch", label: "Drop", files: [{ item: 0, name: "a.txt", state: "waiting", reason: "Waiting", ref: null }] }];
  render(<Jumpstart />);
  await screen.findByText("a.txt: Waiting");
  await waitFor(() => expect(scheduled).toHaveLength(1));
  state.batches[0].files[0] = { ...state.batches[0].files[0], state: "read", reason: "Read" };
  await act(async () => { scheduled.shift()!(); });
  await screen.findByText("a.txt: Read");
  expect(polls).toBe(2);
  expect(scheduled).toHaveLength(0);
});

test("each failed upload stays visible", async () => {
  render(<Jumpstart />);
  await screen.findByText("Start with your files");
  fireEvent.change(screen.getByLabelText("Files"), { target: { files: [new File(["a"], "a.txt"), new File(["b"], "b.txt")] } });
  await waitFor(() => expect(screen.queryByText("Uploading files…")).toBeNull());
  await screen.findByText(/b.txt: Error: Upload refused/);
  expect(screen.getByText(/a.txt: Error: Upload refused/)).toBeDefined();
});

test("the upload limit comes from the server", async () => {
  render(<Jumpstart />);
  await screen.findByText(/7 MB each/);
});
