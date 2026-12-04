/** Journal privacy shape, explicit confirmation and skipped undo feedback. */
import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

let dreams: object[] = [];
let sent: object[] = [];
let fail = false;
let nextOffset: number | null = null;
let requested: string[] = [];
mock.module("../api", () => ({
  ApiError: class extends Error {},
  apiDownload: () => Promise.resolve(),
  apiGet: async (path: string) => { requested.push(path); if (fail) throw new Error("offline"); return { dreams, next_offset: nextOffset }; },
  apiSend: async (method: string, path: string, body: object) => {
    sent.push({ method, path, body });
    return { actions: [{ outcome: "later_change" }] };
  },
}));
const { default: DreamJournal } = await import("./DreamJournal");
beforeEach(() => { dreams = []; sent = []; fail = false; nextOffset = null; requested = []; });
afterEach(cleanup);

test("the empty journal explains the switch", async () => {
  render(<DreamJournal />);
  expect(await screen.findByText(/stays empty until dreaming is switched on/)).toBeDefined();
  expect(screen.queryByRole("button", { name: "Undo dream" })).toBeNull();
});

test("undo requires a separate click and reports later changes kept", async () => {
  dreams = [{ dream: "dream-1", at: "2026-12-04T10:00:00", status: "applied", can_undo: true,
    spaces: { team: { rewrite: 1 } }, actions: [{ action: "action-1", kind: "rewrite", space: "team", undone: false, undo_note: null, can_undo: true }] }];
  render(<DreamJournal />);
  fireEvent.click(await screen.findByRole("button", { name: "Undo change" }));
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
  render(<DreamJournal />);
  await screen.findByRole("heading", { name: "team" });
  expect(screen.queryByRole("button")).toBeNull();
});

test("failed loads can be retried", async () => {
  fail = true;
  render(<DreamJournal />);
  await screen.findByRole("alert");
  fail = false;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByText(/No dreams yet/);
  expect(screen.queryByRole("alert")).toBeNull();
});

test("journal navigation requests the next SQL page", async () => {
  nextOffset = 50;
  render(<DreamJournal />);
  fireEvent.click(await screen.findByRole("button", { name: "Older dreams" }));
  await waitFor(() => expect(requested).toContain("/api/dreams?offset=50"));
  fireEvent.click(screen.getByRole("button", { name: "Newest dreams" }));
  await waitFor(() => expect(requested[requested.length - 1]).toBe("/api/dreams"));
});
