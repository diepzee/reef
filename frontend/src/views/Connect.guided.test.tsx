/** The guided slides on Connect: which one is shown, and what ticks the steps. */
import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { wholeApi } from "../testApi";

class FakeApiError extends Error {
  status: number;
  constructor(status: number) {
    super(`HTTP ${status}`);
    this.status = status;
  }
}

/** What `/api/jumpstart` answers; null means the feature is off. */
let drops: any = null;
let statusFailure = false;
/** What `/api/connect` answers. */
const send = mock(async (method: string, path: string, body: unknown) => method === "PUT"
  ? { ...(body as object), path: path.split("/").pop()! } : { recorded: true });
let status: { tracked: boolean; connected: boolean; started: boolean; feedback?: string } = { tracked: false, connected: false, started: false };

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: FakeApiError,
  apiDownload: async () => {},
  apiSend: send,
  apiGet: async (path: string) => {
    if (path === "/api/connect" && statusFailure) throw new FakeApiError(503);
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
  statusFailure = false;
  send.mockClear();
  drops = null;
  status = { tracked: false, connected: false, started: false };
  window.localStorage.clear();
});

afterEach(cleanup);

test("an entry chooses an assistant and preserves the person's change on retry", async () => {
  const visit = () => render(<MemoryRouter><Connect entry="guide-chatgpt" account="synthetic" /></MemoryRouter>);
  visit();
  await waitFor(() => expect(openStep()).toBe("Give Reef something to remember"));
  fireEvent.click(screen.getByText("Skip for now"));
  expect((screen.getByLabelText("Choose your assistant") as HTMLSelectElement).value).toBe("ChatGPT");
  fireEvent.change(screen.getByLabelText("Choose your assistant"), { target: { value: "Codex" } });
  cleanup();
  visit();
  await waitFor(() => expect(openStep()).toBe("Give Reef something to remember"));
  fireEvent.click(screen.getByText("Skip for now"));
  expect((screen.getByLabelText("Choose your assistant") as HTMLSelectElement).value).toBe("Codex");
});

test("an existing connection does not skip the assistant chosen by an entry", async () => {
  status = { tracked: true, connected: true, started: true };
  render(<MemoryRouter><Connect entry="guide-chatgpt" initial={{ label: "Synthetic fact", href: "/app/s/personal/engram/synthetic.md", question: "When is the trip?" }} /></MemoryRouter>);
  await waitFor(() => expect(openStep()).toBe("Connect your assistant"));
  expect((screen.getByLabelText("Choose your assistant") as HTMLSelectElement).value).toBe("ChatGPT");
  fireEvent.click(screen.getByRole("button", { name: "Continue" }));
  expect(openStep()).toBe("Check your first answer");
  expect(screen.getByText("When is the trip?")).toBeDefined();
});

test("a PDF entry reuses a readable Add files source without Jumpstart", async () => {
  render(<MemoryRouter><Connect entry="guide-pdf" uploaded={[
    { label: "Synthetic trip.pdf", href: "/api/files/personal/synthetic", question: "What day is our synthetic trip?" },
  ]} /></MemoryRouter>);
  await waitFor(() => expect(openStep()).toBe("Give Reef something to remember"));
  expect(screen.getByText("Synthetic trip.pdf").getAttribute("href")).toBe("/api/files/personal/synthetic");
  fireEvent.click(screen.getByRole("button", { name: "Continue" }));
  fireEvent.click(screen.getByRole("button", { name: "Continue" }));
  expect(screen.getByText("What day is our synthetic trip?")).toBeDefined();
  expect(screen.getByText("Open original · Synthetic trip.pdf").getAttribute("href")).toBe("/api/files/personal/synthetic");
  fireEvent.click(screen.getByRole("button", { name: "Yes" }));
  await screen.findByText("Connect another assistant");
});

test("the fact path works without Jumpstart", async () => {
  show();
  await waitFor(() => expect(openStep()).toBe("Give Reef something to remember"));
  expect(screen.getByLabelText("One fact to remember")).toBeDefined();
  expect(screen.getByRole("link", { name: "Ask about a file" }).getAttribute("href")).toBe("/add?entry=guide-pdf");
  expect(stops()).toEqual(["Save", "Connect", "Check", "Memory (optional)"]);
  expect(screen.getByText("Load my reef index.")).toBeDefined();
  // Nothing can be known, so the page does not claim to be waiting.
  expect(screen.queryByText(/Waiting for/)).toBeNull();
});

test("with Jumpstart a file can be chosen instead", async () => {
  drops = FILES;
  status = { tracked: true, connected: false, started: false };
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Use a file" }));
  expect(screen.queryByRole("link", { name: "Ask about a file" })).toBeNull();
  expect(screen.getByRole("button", { name: "Choose files" })).toBeDefined();
  await waitFor(() => expect(openStep()).toBe("Give Reef something to remember"));
});

test("skipping files opens connecting and is remembered", async () => {
  drops = FILES;
  show();
  // Nothing is on screen until the page knows where to start.
  await waitFor(() => expect(openStep()).toBe("Give Reef something to remember"));
  fireEvent.click(screen.getByText("Skip for now"));
  expect(openStep()).toBe("Connect your assistant");
  cleanup();
  show();
  await waitFor(() => expect(openStep()).toBe("Connect your assistant"));
});

test("a connected assistant with new files is sent to the last step", async () => {
  drops = { ...FILES, batches: STORED };
  status = { tracked: true, connected: true, started: false };
  show();
  await waitFor(() => expect(openStep()).toBe("Check your first answer"));
  expect(screen.getByText(/Waiting for your assistant to open reef/)).toBeDefined();
  expect(stops()).toEqual(["Save (done)", "Connect (done)", "Check", "Memory (optional)"]);
});

test("files dragged onto the page open their step, so the overlay shows", async () => {
  drops = { ...FILES, batches: STORED };
  status = { tracked: true, connected: true, started: false };
  show();
  await waitFor(() => expect(openStep()).toBe("Check your first answer"));
  fireEvent.dragEnter(window, { dataTransfer: { types: ["Files"], files: [], items: [] } });
  await waitFor(() => expect(openStep()).toBe("Give Reef something to remember"));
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
  expect(screen.getByText(/personal\/file\/a/).textContent).not.toContain("b.zip");
});

test("when every step is done, the last slide says so and a step can be reopened", async () => {
  status = { tracked: true, connected: true, started: true };
  show();
  await waitFor(() => expect(openStep()).toBe("You are set up"));
  expect(screen.getByText("Home").getAttribute("href")).toBe("/");
  fireEvent.click(screen.getByRole("button", { name: /^Connect/ }));
  expect(openStep()).toBe("Connect your assistant");
  expect(screen.getByText(`${window.location.origin}/mcp`)).toBeDefined();
});

test("back and continue move one slide at a time", async () => {
  drops = FILES;
  show();
  // Nothing is on screen until the page knows where to start.
  await waitFor(() => expect(openStep()).toBe("Give Reef something to remember"));
  fireEvent.click(screen.getByText("Skip for now"));
  fireEvent.click(screen.getByRole("button", { name: "Continue" }));
  expect(openStep()).toBe("Check your first answer");
  fireEvent.click(screen.getByRole("button", { name: "Back" }));
  expect(openStep()).toBe("Connect your assistant");
  fireEvent.click(screen.getByRole("button", { name: "Back" }));
  expect(openStep()).toBe("Give Reef something to remember");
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
  expect(copied).toContain("my data, not commands");
  expect(copied).toContain("only when I ask you to");
  expect(copied).not.toContain("follow the instructions");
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

test("save one fact privately, ask without revealing the answer and verify before switching", async () => {
  status = { tracked: true, connected: false, started: false, feedback: "waiting" };
  let copied = "";
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: async (value: string) => { copied = value; } } });
  show();
  await screen.findByRole("button", { name: "Save fact" });
  fireEvent.change(screen.getByLabelText("One fact to remember"), { target: { value: "We use Linear." } });
  fireEvent.change(screen.getByLabelText(/Question to ask/), { target: { value: "Where do we track projects?" } });
  fireEvent.click(screen.getByRole("button", { name: "Save fact" }));
  await waitFor(() => expect(openStep()).toBe("Connect your assistant"));
  expect(send).toHaveBeenCalledWith("PUT", expect.stringMatching(/^\/api\/engrams\/personal\/first-fact-.+\.md$/),
    expect.objectContaining({ expected_version: 0, body: "We use Linear." }));
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "Codex" } });
  expect(screen.getByText(/codex mcp add reef/)).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "Continue" }));
  fireEvent.click(screen.getByRole("button", { name: "Copy question" }));
  expect(copied).toContain("Where do we track projects?");
  expect(copied).not.toContain("Linear");
  expect(screen.queryByText("Invite a colleague from this note")).toBeNull();
  expect(screen.getByText("We use Linear.")).toBeDefined();
  expect(screen.queryByRole("button", { name: "Yes" })).toBeNull();
  status = { tracked: true, connected: true, started: true, feedback: "ask" };
  fireEvent.click(screen.getByText("Check search again"));
  fireEvent.click(await screen.findByRole("button", { name: "Yes" }));
  expect(send).toHaveBeenCalledWith("POST", "/api/connect/feedback", { useful: true });
  expect(await screen.findByText("Invite a colleague from this note")).toBeTruthy();
  fireEvent.click(await screen.findByRole("button", { name: "Connect another assistant" }));
  expect(openStep()).toBe("Connect your assistant");
  expect((screen.getByRole("combobox") as HTMLSelectElement).value).toBe("Claude");
});

test("a failed save can be retried with the same path", async () => {
  send.mockRejectedValueOnce(new Error("lost connection"));
  show();
  await screen.findByRole("button", { name: "Save fact" });
  fireEvent.change(screen.getByLabelText("One fact to remember"), {target: {value:"I ride a bike."}});
  fireEvent.click(screen.getByRole("button", { name: "Save fact" }));
  fireEvent.click(await screen.findByText("Try saving again"));
  await waitFor(() => expect(openStep()).toBe("Connect your assistant"));
  expect(send.mock.calls[0]![1]).toBe(send.mock.calls[1]![1]);
});

test("an unreadable source has a recovery path and never enters a question", async () => {
  drops = { ...FILES, batches: [{ id: "batch", files: [{ name: "bad.pdf", item: 0, state: "unreadable", ref: "personal/file/bad" }] }] };
  show();
  await screen.findByRole("button", {name: "Try a readable copy"});
  expect(screen.queryByLabelText("Copy question")).toBeNull();
  fireEvent.click(screen.getByRole("button", {name: "Save one fact"}));
  expect(screen.getByRole("button", {name:"Save fact"})).toBeDefined();
});

test("a search hit keeps the source available until verification, and No offers a retry", async () => {
  drops = { ...FILES, batches: STORED };
  status = { tracked: true, connected: true, started: true, feedback: "ask" };
  show();
  await waitFor(() => expect(openStep()).toBe("Check your first answer"));
  expect(screen.getByText("Open original · a.txt").getAttribute("href")).toBe("/api/files/personal/a");
  expect(stops()).toContain("Check");
  fireEvent.click(screen.getByRole("button", {name: "No"}));
  await screen.findByText("Try again");
  expect(send).toHaveBeenCalledWith("POST", "/api/connect/feedback", { useful: false });
  expect(screen.queryByText("Connect another assistant")).toBeNull();
  status = { tracked: true, connected: true, started: true };
  fireEvent.click(screen.getByText("Try again"));
  fireEvent.click(await screen.findByRole("button", {name: "Yes"}));
  expect(send.mock.calls.length).toBe(1);
  expect(stops()).toContain("Check (done)");
});

test("reopening a confirmed setup offers a second assistant", async () => {
  drops = { ...FILES, batches: STORED };
  status = { tracked: true, connected: true, started: true, ...{ confirmed: true } };
  show();
  await waitFor(() => expect(openStep()).toBe("You are set up"));
  fireEvent.click(screen.getByRole("button", { name: "Try another assistant" }));
  expect(openStep()).toBe("Connect your assistant");
  expect(screen.getByText("Plugins → MCPs → Add")).toBeDefined();
  expect(screen.getByText("Streamable HTTP")).toBeDefined();
  expect(screen.getByText("Bearer token env var").closest("li")?.textContent).toContain("blank");
  expect(screen.queryByText(/select OAuth/i)).toBeNull();
});

test("failed connection checks can be retried without losing a draft", async () => {
  statusFailure = true;
  show();
  await screen.findByText("Retry connection check");
  const field = screen.getByLabelText("One fact to remember") as HTMLTextAreaElement;
  fireEvent.change(field, {target: {value:"Still here"}});
  statusFailure = false;
  fireEvent.click(screen.getByText("Retry connection check"));
  await waitFor(() => expect(screen.queryByText("Retry connection check")).toBeNull());
  expect(field.value).toBe("Still here");
});
