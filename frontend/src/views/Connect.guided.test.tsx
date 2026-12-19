/** The guided slides on Connect: which one is shown, and what ticks the steps. */
import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

class FakeApiError extends Error {
  status: number;
  constructor(status: number) {
    super(`HTTP ${status}`);
    this.status = status;
  }
}

/** What `/api/jumpstart` answers; null means the feature is off. */
let drops: any = null;
/** What `/api/connect` answers. */
const send = mock(async (_method: string, _path: string, _body: unknown) => ({ recorded: true }));
let status: { tracked: boolean; connected: boolean; started: boolean; feedback?: string } = { tracked: false, connected: false, started: false };

// Other test files replace ../api for the whole Bun run. Own the complete
// mock before importing the view, as the other view tests do.
mock.module("../api", () => ({
  ApiError: FakeApiError,
  apiDownload: async () => {},
  apiSend: send,
  apiGet: async (path: string) => {
    if (path === "/api/connect") return structuredClone(status);
    if (path === "/api/jumpstart" && drops) return structuredClone(drops);
    throw new FakeApiError(404);
  },
}));

const { default: Connect } = await import("./Connect");

const FILES = { enabled: true, reading_enabled: true, max_files: 50, max_bytes: 7_000_000, pages_per_file: 3, batches: [] as any[] };
const STORED = [{ id: "batch", label: "Drop", files: [
  { item: 0, name: "a.txt", state: "read", reason: "Read", ref: "personal/file/a" },
  { item: 1, name: "c.pdf", state: "refused", reason: "Larger than 7 MB", ref: null },
] }];

function show() {
  return render(<MemoryRouter><Connect /></MemoryRouter>);
}

/** The slide on screen, by its heading. */
function openStep(): string | null {
  return document.querySelector(".guide-slide:not([hidden]) h2")?.textContent ?? null;
}

/** The step buttons on top, with "(done)" where a step is ticked. */
function stops(): string[] {
  return Array.from(document.querySelectorAll(".guide-stop-title")).map(stop => stop.textContent ?? "");
}

beforeEach(() => {
  drops = null;
  status = { tracked: false, connected: false, started: false };
  window.localStorage.clear();
});

afterEach(cleanup);

test("without the file feature there are two steps, and connecting is open", async () => {
  show();
  await waitFor(() => expect(openStep()).toBe("Connect your assistant"));
  expect(stops()).toEqual(["Connect", "Start", "Memory (optional)"]);
  expect(screen.getByText("Load my reef index.")).toBeDefined();
  // Nothing can be known, so the page does not claim to be waiting.
  expect(screen.queryByText(/Waiting for/)).toBeNull();
});

test("with the file feature the files step is first and open", async () => {
  drops = FILES;
  status = { tracked: true, connected: false, started: false };
  show();
  await waitFor(() => expect(openStep()).toBe("Add your files"));
});

test("skipping files opens connecting and is remembered", async () => {
  drops = FILES;
  show();
  // Nothing is on screen until the page knows where to start.
  await waitFor(() => expect(openStep()).toBe("Add your files"));
  fireEvent.click(screen.getByText("I have no files. Skip this step."));
  expect(openStep()).toBe("Connect your assistant");
  cleanup();
  show();
  await waitFor(() => expect(openStep()).toBe("Connect your assistant"));
});

test("a connected assistant with new files is sent to the last step", async () => {
  drops = { ...FILES, batches: STORED };
  status = { tracked: true, connected: true, started: false };
  show();
  await waitFor(() => expect(openStep()).toBe("Tell your assistant to start"));
  expect(screen.getByText(/Waiting for your assistant to open reef/)).toBeDefined();
  expect(stops()).toEqual(["Add files (done)", "Connect (done)", "Start", "Memory (optional)"]);
});

test("files dragged onto the page open their step, so the overlay shows", async () => {
  drops = { ...FILES, batches: STORED };
  status = { tracked: true, connected: true, started: false };
  show();
  await waitFor(() => expect(openStep()).toBe("Tell your assistant to start"));
  fireEvent.dragEnter(window, { dataTransfer: { types: ["Files"], files: [], items: [] } });
  await waitFor(() => expect(openStep()).toBe("Add your files"));
  expect(screen.getByText(/Drop to add your files/).closest("[hidden]")).toBeNull();
});

test("the copied message lists the stored files, the page shows only the request", async () => {
  drops = { ...FILES, batches: [{ ...STORED[0]!, files: [...STORED[0]!.files, { item: 2, name: "b.zip", state: "not_read", reason: "Not readable (ZIP)", ref: "personal/file/b" }] }] };
  status = { tracked: true, connected: true, started: false };
  let copied = "";
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: async (text: string) => { copied = text; } } });
  show();
  await screen.findByText(/The copied message also lists your files/);
  fireEvent.click(screen.getByLabelText("Copy message"));
  await screen.findByLabelText("Copied");
  expect(copied).toContain("- a.txt: personal/file/a");
  expect(copied).toContain("- b.zip: personal/file/b");
  expect(copied).not.toContain("c.pdf");
  expect(screen.queryByText(/personal\/file\/a/)).toBeNull();
});

test("when every step is done, the last slide says so and a step can be reopened", async () => {
  status = { tracked: true, connected: true, started: true };
  show();
  await waitFor(() => expect(openStep()).toBe("You are set up"));
  expect(screen.getByText("Index").getAttribute("href")).toBe("/index");
  fireEvent.click(screen.getByRole("button", { name: /^Connect/ }));
  expect(openStep()).toBe("Connect your assistant");
  expect(screen.getByText(`${window.location.origin}/mcp`)).toBeDefined();
});

test("back and continue move one slide at a time", async () => {
  drops = FILES;
  show();
  // Nothing is on screen until the page knows where to start.
  await waitFor(() => expect(openStep()).toBe("Add your files"));
  fireEvent.click(screen.getByText("I have no files. Skip this step."));
  fireEvent.click(screen.getByRole("button", { name: "Continue" }));
  expect(openStep()).toBe("Tell your assistant to start");
  fireEvent.click(screen.getByRole("button", { name: "Back" }));
  expect(openStep()).toBe("Connect your assistant");
  fireEvent.click(screen.getByRole("button", { name: "Back" }));
  expect(openStep()).toBe("Add your files");
});

test("the optional step is offered once set up, and saying it is done is remembered", async () => {
  status = { tracked: true, connected: true, started: true };
  let copied = "";
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: async (text: string) => { copied = text; } } });
  show();
  // Someone who is set up is not sent to the optional step, only told of it.
  await waitFor(() => expect(openStep()).toBe("You are set up"));
  fireEvent.click(screen.getByText("make reef your default memory"));
  expect(openStep()).toBe("Make it your default memory");
  fireEvent.click(screen.getByLabelText("Copy text"));
  await screen.findByLabelText("Copied");
  expect(copied).toContain("load my reef index");
  fireEvent.click(screen.getByText("I have done this"));
  expect(openStep()).toBe("You are set up");
  expect(screen.queryByText("make reef your default memory")).toBeNull();
  cleanup();
  show();
  await waitFor(() => expect(stops()).toContain("Memory (done)"));
});

test("a person can confirm usefulness without sending answer text", async () => {
  status = { tracked: true, connected: true, started: true, feedback: "ask" };
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Yes" }));
  await screen.findByText("Thanks for the feedback.");
  expect(send).toHaveBeenCalledWith("POST", "/api/connect/feedback", { useful: true });
  expect(screen.queryByRole("button", { name: "No" })).toBeNull();
});
