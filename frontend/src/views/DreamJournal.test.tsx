/** Journal privacy shape, explicit confirmation and skipped undo feedback. */
import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { wholeApi } from "../testApi";

let dreams: object[] = [];
let sent: object[] = [];
let fail = false;
let nextOffset: number | null = null;
let requested: string[] = [];
let dreaming: object | undefined;
mock.module("../api", () => ({
  ...wholeApi,
  ApiError: class extends Error {},
  apiDownload: () => Promise.resolve(),
  apiGet: async (path: string) => { requested.push(path); if (fail) throw new Error("offline"); return { dreams, next_offset: nextOffset, dreaming }; },
  apiSend: async (method: string, path: string, body: object) => {
    sent.push({ method, path, body });
    return { actions: [{ outcome: "later_change" }] };
  },
}));
const { default: DreamJournal } = await import("./DreamJournal");
const renderJournal = () => render(<MemoryRouter><DreamJournal /></MemoryRouter>);
beforeEach(() => { dreams = []; sent = []; fail = false; nextOffset = null; requested = []; dreaming = undefined; });
afterEach(cleanup);

test("the empty journal says dreaming is not switched on for Reef, and invites nothing", async () => {
  dreaming = { available: false, allowed_spaces: 0, owned_spaces: ["team"] };
  renderJournal();
  expect(await screen.findByText(/Dreaming is not switched on for Reef yet\. There is nothing for you to switch on\. This journal fills once it is\./)).toBeDefined();
  expect(screen.queryByText(/outside AI/i)).toBeNull();
  expect(screen.queryByRole("link")).toBeNull();
  expect(screen.queryByRole("button", { name: "Undo dream" })).toBeNull();
});

test("the empty journal points an owner to the spaces where they can allow outside AI", async () => {
  dreaming = { available: true, allowed_spaces: 0, owned_spaces: ["personal", "my team"] };
  renderJournal();
  expect(await screen.findByText(/Dreaming only runs in spaces whose owner allows outside AI\. The owner does that on the space’s page, under “Outside AI access”\./)).toBeDefined();
  expect(screen.getByRole("link", { name: "personal" }).getAttribute("href")).toBe("/s/personal#outside-ai");
  expect(screen.getByRole("link", { name: "my team" }).getAttribute("href")).toBe("/s/my%20team#outside-ai");
});

test("the empty journal tells a person who owns no space that only an owner can allow it", async () => {
  dreaming = { available: true, allowed_spaces: 0, owned_spaces: [] };
  renderJournal();
  expect(await screen.findByText("You own no space, and only a space’s owner can allow it.")).toBeDefined();
  expect(screen.queryByRole("link")).toBeNull();
});

test("the empty journal only says when to expect a dream once a space allows outside AI", async () => {
  dreaming = { available: true, allowed_spaces: 1, owned_spaces: ["personal"] };
  renderJournal();
  expect(await screen.findByText("No dreams yet. A dream runs after a space’s owner uses Reef. It shows here when it finds a plan whose date has passed.")).toBeDefined();
  expect(screen.queryByText(/outside AI/i)).toBeNull();
  expect(screen.queryByRole("link")).toBeNull();
});

test("undo requires a separate click and reports later changes kept", async () => {
  dreams = [{ dream: "dream-1", at: "2026-12-04T10:00:00", status: "applied", can_undo: true,
    spaces: { team: { rewrite: 1 } }, actions: [{ action: "action-1", kind: "rewrite", space: "team", path: "plan.md", undone: false, undo_note: null, can_undo: true }] }];
  renderJournal();
  expect((await screen.findByRole("link", { name: "plan.md" })).getAttribute("href")).toBe("/s/team/engram/plan.md");
  expect(screen.getByRole("link", { name: "team" }).getAttribute("href")).toBe("/s/team");
  fireEvent.click(screen.getByRole("button", { name: "Undo change" }));
  expect(sent).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "Confirm undo" }));
  await waitFor(() => expect(sent).toEqual([{ method: "POST", path: "/api/dreams/undo", body: { dream: "dream-1", action: "action-1" } }]));
  expect((await screen.findByRole("status")).textContent).toContain("0 changes undone. 1 changes kept.");
  fireEvent.click(screen.getByRole("button", { name: "Undo dream" }));
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(sent).toHaveLength(1);
});

test("a viewer has no undo controls", async () => {
  dreams = [{ dream: "dream-1", at: "2026-12-04T10:00:00", status: "shared", can_undo: false,
    spaces: { team: { rewrite: 1 } }, actions: [{ action: "action-1", kind: "rewrite", space: "team", undone: false, undo_note: null, can_undo: false }] }];
  renderJournal();
  await screen.findByRole("heading", { name: "team" });
  expect(screen.queryByRole("button")).toBeNull();
});

test("failed loads can be retried", async () => {
  fail = true;
  renderJournal();
  await screen.findByRole("alert");
  fail = false;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByText(/No dreams yet/);
  expect(screen.queryByRole("alert")).toBeNull();
});

test("journal navigation requests the next SQL page", async () => {
  nextOffset = 50;
  renderJournal();
  fireEvent.click(await screen.findByRole("button", { name: "Older dreams" }));
  await waitFor(() => expect(requested).toContain("/api/dreams?offset=50"));
  fireEvent.click(screen.getByRole("button", { name: "Newest dreams" }));
  await waitFor(() => expect(requested[requested.length - 1]).toBe("/api/dreams"));
});
