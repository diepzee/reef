import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { wholeApi } from "../testApi";
import { MeContext } from "../useMe";
import type { Me } from "../types";
class FakeApiError extends Error { constructor(public status: number) { super("denied"); } }
const source = { space: "team", path: "launch.md", title: "Synthetic launch", contributor: "Alice", version: 1, body: "Launch on 8 May." };
let revoked = false;
let deferReads = false;
const pending: { resolve: (value: typeof source) => void; reject: (problem: unknown) => void }[] = [];
const clipboard = mock(async (_text: string) => {});
const originalClipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");
const get = mock(async (path: string) => {
  if (path === "/api/connect") return { connected: true, first_client: "claude" };
  if (deferReads) return new Promise<typeof source>((resolve, reject) => pending.push({ resolve, reject }));
  if (revoked) throw new FakeApiError(404);
  const { body, ...metadata } = source;
  return path.endsWith("/source") ? source : metadata;
});
const send = mock(async (_method: string, _path: string, _body: unknown) => { if (revoked) throw new FakeApiError(404); return source; });
mock.module("../api", () => ({ ...wholeApi, ApiError: FakeApiError, apiGet: get, apiSend: send }));
// Use the real provider: mock.module persists across Bun test files and would
// replace other views' account/avatar/view-origin context in hosted file order.
const person: Me = { person_id: "recipient", email: "bob@example.test", display_name: "Bob", avatar: null, view_origin: null };
const { default: InvitedNote } = await import("./InvitedNote");
beforeEach(() => {
  revoked = false; deferReads = false; pending.length = 0; source.version = 1;
  get.mockClear(); send.mockClear(); clipboard.mockReset(); clipboard.mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: clipboard } });
});
afterEach(() => {
  cleanup();
  if (originalClipboard) Object.defineProperty(navigator, "clipboard", originalClipboard);
  else Reflect.deleteProperty(navigator, "clipboard");
});
function show(me: Me = person) { return render(<MeContext.Provider value={{ me, setAvatar: () => {} }}><MemoryRouter initialEntries={["/invited/team/note/launch"]}><Routes><Route path="/invited/:spaceId/note/:noteId" element={<InvitedNote />} /></Routes></MemoryRouter></MeContext.Provider>); }
test("viewing is not acceptance, and the source comes before assistant setup", async () => {
  show(); await screen.findByText("Open shared note");
  expect(screen.queryByText(source.body)).toBeNull(); expect(send).toHaveBeenCalledTimes(0);
  fireEvent.click(screen.getByText("Open shared note")); await screen.findByText(source.body);
  expect(send).toHaveBeenCalledTimes(1); expect(screen.getByText(/Contributed by Alice/)).toBeTruthy();
  expect(screen.queryByText("Did the answer match your source and help you?")).toBeNull();
  fireEvent.click(screen.getByText("I've already connected Claude"));
  expect(screen.getByText(/Quote the supporting passage and cite this note/)).toBeTruthy();
  expect(screen.queryByText("Did the answer match your source and help you?")).toBeNull();
  fireEvent.click(screen.getByText("I have an answer to compare")); fireEvent.click(screen.getByText("Yes"));
  await screen.findByText(/Thanks for checking the source/);
  expect(send).toHaveBeenCalledTimes(2);
  expect(send.mock.calls[1]).toEqual(["POST", "/api/invited/team/note/launch/feedback", { useful: true, version: 1 }]);
});
test("a new connector can be set up after inspecting the same source", async () => {
  show(); fireEvent.click(await screen.findByText("Open shared note")); await screen.findByText(source.body);
  fireEvent.change(screen.getByLabelText("Choose your assistant"), { target: { value: "ChatGPT" } });
  fireEvent.click(screen.getByRole("button", { name: "Connect an assistant" }));
  expect(screen.getByText(/same Reef account/)).toBeTruthy();
  fireEvent.click(screen.getByText("Continue to the question")); expect(screen.getByText(/Start a new chat in ChatGPT/)).toBeTruthy();
});
test("wrong account reveals no source, and retry recovers once authorized", async () => {
  revoked = true; show(); await screen.findByText("This shared note is unavailable for this account");
  expect(screen.getByText("bob@example.test")).toBeTruthy(); expect(screen.queryByText(source.title)).toBeNull();
  expect(screen.queryByText(source.body)).toBeNull();
  revoked = false; fireEvent.click(screen.getByText("Try again")); await screen.findByText("Open shared note");
  expect(send).toHaveBeenCalledTimes(0);
});
test("returning to a revoked source clears displayed content", async () => {
  show(); fireEvent.click(await screen.findByText("Open shared note")); await screen.findByText(source.body);
  revoked = true; fireEvent.focus(window); await screen.findByText("This shared note is unavailable for this account");
  expect(screen.queryByText(source.body)).toBeNull();
});

 test("a changed source requires a fresh answer comparison", async () => {
  show(); fireEvent.click(await screen.findByText("Open shared note")); await screen.findByText(source.body);
  fireEvent.click(screen.getByText("I've already connected Claude"));
  fireEvent.click(screen.getByText("I have an answer to compare")); fireEvent.click(screen.getByText("Yes"));
  await screen.findByText(/Thanks for checking the source/);
  source.version = 2; fireEvent.focus(window);
  await screen.findByText("I have an answer to compare");
  expect(screen.queryByText(/Thanks for checking the source/)).toBeNull();
});

test("refreshes and copying do not accept or reopen, source navigation does", async () => {
  show(); fireEvent.click(await screen.findByText("Open shared note")); await screen.findByText(source.body);
  expect(send.mock.calls[0]).toEqual(["POST", "/api/invited/team/note/launch", {}]);
  fireEvent.focus(window);
  expect(send).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText(/Open original/));
  expect(send.mock.calls[1]).toEqual(["POST", "/api/invited/team/note/launch/open", {}]);
});

test("optional helpfulness measurement failure does not block the flow", async () => {
  show(); fireEvent.click(await screen.findByText("Open shared note")); await screen.findByText(source.body);
  fireEvent.click(screen.getByText("I've already connected Claude"));
  fireEvent.click(screen.getByText("I have an answer to compare"));
  send.mockRejectedValueOnce(new Error("analytics unavailable"));
  fireEvent.click(screen.getByText("Yes"));
  await screen.findByText(/Thanks for checking the source/);
});


test("a previous Claude connection does not confirm the selected ChatGPT connection", async () => {
  // The account-wide status fixture says connected from Claude; it is not
  // evidence that the newly selected assistant has been configured.
  show(); fireEvent.click(await screen.findByText("Open shared note")); await screen.findByText(source.body);
  fireEvent.click(screen.getByText("I've already connected Claude"));
  expect(screen.getByText(/Start a new chat in Claude/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Choose your assistant"), { target: { value: "ChatGPT" } });
  expect(screen.queryByText(/Start a new chat/)).toBeNull();
  expect(screen.queryByText("Use my connected assistant")).toBeNull();
  expect(screen.getByText("Connect ChatGPT to Reef, or continue if you have already set it up.")).toBeTruthy();
  expect(screen.getByText("I've already connected ChatGPT")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Connect an assistant" }));
  expect(screen.getByText(/same Reef account/)).toBeTruthy();
  fireEvent.click(screen.getByText("Continue to the question"));
  expect(screen.getByText(/Start a new chat in ChatGPT/)).toBeTruthy();
  expect(get.mock.calls.some(([path]) => path === "/api/connect")).toBe(false);
});

async function openQuestion() {
  const view = show();
  fireEvent.click(await screen.findByText("Open shared note"));
  await screen.findByText(source.body);
  await waitFor(() => expect(get.mock.calls.some(([path]) => path.endsWith("/source"))).toBe(true));
  fireEvent.click(screen.getByText("I've already connected Claude"));
  return view;
}
function beginRead(kind: "focus" | "copy") {
  if (kind === "focus") fireEvent.focus(window);
  else fireEvent.click(screen.getByText("Copy question"));
}
const refusal = "This shared note is unavailable for this account";
for (const old of ["focus", "copy"] as const) {
  for (const newest of ["focus", "copy"] as const) {
    test(`late ${old} success cannot restore a source after newer ${newest} revocation`, async () => {
      await openQuestion(); deferReads = true;
      beginRead(old); beginRead(newest); expect(pending.length).toBe(2);
      await act(async () => pending[1]!.reject(new FakeApiError(404)));
      await screen.findByText(refusal); expect(screen.queryByText(source.body)).toBeNull();
      await act(async () => pending[0]!.resolve({ ...source }));
      expect(screen.getByText(refusal)).toBeTruthy(); expect(screen.queryByText(source.body)).toBeNull();
      expect(clipboard).toHaveBeenCalledTimes(0);
    });
    test(`newer ${newest} edit survives obsolete ${old} success and requires comparison again`, async () => {
      await openQuestion();
      fireEvent.click(screen.getByText("I have an answer to compare")); fireEvent.click(screen.getByText("Yes"));
      await screen.findByText(/Thanks for checking the source/);
      deferReads = true; beginRead(old); beginRead(newest); expect(pending.length).toBe(2);
      const edited = { ...source, version: 2, body: "Launch moved to 9 May." };
      await act(async () => pending[1]!.resolve(edited));
      await screen.findByText(edited.body);
      await act(async () => pending[0]!.resolve({ ...source }));
      expect(screen.getByText(edited.body)).toBeTruthy(); expect(screen.queryByText(source.body)).toBeNull();
      expect(screen.queryByText(/Thanks for checking the source/)).toBeNull();
      expect(screen.getByText("I have an answer to compare")).toBeTruthy();
      expect(clipboard).toHaveBeenCalledTimes(0);
    });
    test(`obsolete ${old} refusal cannot clear a newer ${newest} edit`, async () => {
      await openQuestion(); deferReads = true; beginRead(old); beginRead(newest);
      const edited = { ...source, version: 2, body: "Launch moved to 9 May." };
      await act(async () => pending[1]!.resolve(edited)); await screen.findByText(edited.body);
      await act(async () => pending[0]!.reject(new FakeApiError(404)));
      expect(screen.getByText(edited.body)).toBeTruthy(); expect(screen.queryByText(refusal)).toBeNull();
    });
  }
}
test("an obsolete clipboard completion cannot mark the newer source as copied", async () => {
  await openQuestion();
  let finish!: () => void;
  clipboard.mockImplementationOnce(() => new Promise<void>(resolve => { finish = resolve; }));
  beginRead("copy"); await waitFor(() => expect(clipboard).toHaveBeenCalledTimes(1));
  deferReads = true; beginRead("focus");
  await act(async () => pending[0]!.resolve({ ...source, version: 2, body: "Launch moved to 9 May." }));
  await screen.findByText("Launch moved to 9 May.");
  await act(async () => finish());
  expect(screen.queryByText("Copied")).toBeNull(); expect(screen.getByText("Copy question")).toBeTruthy();
});
test("unmount invalidates pending copy revalidation before a clipboard write", async () => {
  const view = await openQuestion(); deferReads = true; beginRead("copy");
  view.unmount();
  await act(async () => pending[0]!.resolve({ ...source }));
  expect(clipboard).toHaveBeenCalledTimes(0);
});


test("account identity belongs to each provider rather than a global hook fixture", async () => {
  revoked = true;
  const first = show();
  await screen.findByText("bob@example.test");
  first.unmount();
  show({ ...person, person_id: "other-recipient", email: "other@example.test" });
  await screen.findByText("other@example.test");
  expect(screen.queryByText("bob@example.test")).toBeNull();
  expect(screen.queryByText(source.title)).toBeNull();
  expect(screen.queryByText(source.body)).toBeNull();
});
