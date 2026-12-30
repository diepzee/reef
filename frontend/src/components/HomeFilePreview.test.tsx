import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { wholeApi } from "../testApi";
import type { LibraryFile } from "../libraryFile";
class Denied extends Error { constructor(public status: number) { super("denied"); } }
const source = { space: "team", key: "attachments/exact & key" };
const example: LibraryFile = { ...source, filename: "Fresh name.txt", mime: "text/plain", size: 12, description: "Synthetic source", added: new Date().toISOString(), text_status: "read", pages: 1, engram: null, dropped: false };
let metadata: () => Promise<LibraryFile>;
let text: () => Promise<unknown>;
let phone = false;
const get = mock((path: string) => path.startsWith("/api/files/metadata?") ? metadata() : text());
mock.module("../api", () => ({ ...wholeApi, ApiError: Denied, apiGet: get }));
mock.module("../useMediaQuery", () => ({ useMediaQuery: () => phone }));
const { HomeFilePreview } = await import("./HomeFilePreview");
let background: HTMLDivElement, trigger: HTMLButtonElement;
beforeEach(() => {
  get.mockClear(); phone = false;
  metadata = async () => ({ ...example });
  text = async () => ({page: 1, pages: 1, text: "Synthetic supporting passage"});
  background = document.createElement("div"); trigger = document.createElement("button");
  trigger.textContent = "Original shortcut"; background.append(trigger); document.body.append(background);
});
afterEach(() => { cleanup(); background.remove(); });
function show(close = mock(() => {})) {
  return { close, ...render(<MemoryRouter><HomeFilePreview source={source} trigger={trigger} background={{current: background}} onClose={close} /></MemoryRouter>) };
}
for (const [status, label] of [["read", "Read"], ["waiting", "Waiting to be read"], ["unreadable", "Could not be read"]]) {
  test(`fresh exact-key preview shows ${status}, keeps original action and focuses close`, async () => {
    metadata = async () => ({ ...example, text_status: status!, pages: status === "read" ? 1 : 0 });
    const view = show();
    await screen.findByText(label!);
    expect(new URLSearchParams(get.mock.calls[0]![0].split("?")[1]).get("key")).toBe(source.key);
    expect(screen.getByRole("link", {name: "Open file"}).getAttribute("target")).toBe("_blank");
    expect(document.activeElement).toBe(screen.getByRole("button", {name: "Close preview"}));
    fireEvent.keyDown(window, {key: "Escape"}); expect(view.close).toHaveBeenCalledTimes(1);
    view.unmount(); expect(document.activeElement).toBe(trigger);
  });
}
test("return revalidation clears source and late responses cannot reverse a refusal", async () => {
  show(); await screen.findByText("Synthetic supporting passage");
  const pending: {resolve: (v: LibraryFile) => void; reject: (e: unknown) => void}[] = [];
  metadata = () => new Promise((resolve, reject) => pending.push({resolve, reject}));
  fireEvent.focus(window); fireEvent.focus(window);
  expect(screen.queryByText(example.filename)).toBeNull();
  await act(async () => pending[1]!.reject(new Denied(404)));
  await screen.findByText(/unavailable or you no longer have access/);
  await act(async () => pending[0]!.resolve(example));
  expect(screen.queryByRole("link", {name: "Open file"})).toBeNull();
  expect(screen.queryByText("Synthetic supporting passage")).toBeNull();
  expect(screen.queryByText(example.filename)).toBeNull();
});
test("permission loss between metadata and text clears all preview metadata", async () => {
  text = async () => { throw new Denied(404); };
  show(); await screen.findByText(/unavailable or you no longer have access/);
  expect(screen.queryByText(example.filename)).toBeNull();
  expect(screen.queryByRole("link", {name: "Open file"})).toBeNull();
});
test("an error can retry without stale shortcut metadata", async () => {
  metadata = async () => { throw new Error("offline"); };
  show(); await screen.findByText(/Could not load this file/);
  metadata = async () => example;
  fireEvent.click(screen.getByRole("button", {name: "Try again"}));
  await screen.findByText("Synthetic supporting passage");
});
test("phone preview contains keyboard focus and restores its shortcut on close", async () => {
  phone = true;
  const view = show(); await screen.findByText("Synthetic supporting passage");
  expect(background.inert).toBe(true);
  const close = screen.getByRole("button", {name: "Close preview"});
  const open = screen.getByRole("link", {name: "Open file"});
  open.focus(); fireEvent.keyDown(open, {key: "Tab"}); expect(document.activeElement).toBe(close);
  fireEvent.keyDown(close, {key: "Tab", shiftKey: true}); expect(document.activeElement).toBe(open);
  fireEvent.click(close); expect(view.close).toHaveBeenCalledTimes(1);
  view.unmount(); expect(background.inert).toBe(false); expect(document.activeElement).toBe(trigger);
});
test("closing while metadata loads cannot reopen the panel", async () => {
  let finish!: (f: LibraryFile) => void;
  metadata = () => new Promise(resolve => {finish = resolve;});
  const view = show(); await screen.findByText("Loading file…"); view.unmount();
  await act(async () => finish(example));
  expect(screen.queryByRole("complementary")).toBeNull();
});
