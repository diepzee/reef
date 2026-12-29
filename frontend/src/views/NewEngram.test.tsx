/**
 * Choosing a new engram's path: the part of the form that answers while you
 * type, and the handover to the editor once the path is settled.
 *
 * `engramPath.test.ts` covers normalizing and judging a path as pure
 * functions. What is only visible by rendering is whether the answer
 * reaches the screen, whether the button is disabled when it should be,
 * and — the one that matters — that the path the editor goes on to save
 * under is the normalized one. The editor cannot rename an engram, so a path
 * that is wrong here is wrong forever.
 *
 * The real editor is rendered rather than a stand-in. That is partly a
 * better test (it follows the path all the way to the request) and partly
 * a constraint: `mock.module` replaces a module for the whole `bun test`
 * run, so stubbing `./Editor` here would hand the stub to `Editor.test.tsx`
 * as well. Each component is imported by exactly one test file.
 */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { wholeApi } from "../testApi";
import { bodyEditor, writeBody } from "../testEditor";

let sent: Array<{ method: string; path: string; body?: unknown }> = [];
let rejectSave = false;

class FakeApiError extends Error {
  status = 409;
  code = "version_conflict";
}

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: FakeApiError,
  apiGet: (path: string) => {
    if (path === "/api/folders") return Promise.resolve({
      max_file_bytes: 1000,
      spaces: [
        { space: "personal", writable: true, folders: [] },
        { space: "trip", writable: true, folders: [{ id: "papers", path: "Papers", name: "Papers" }] },
        { space: "club", writable: false, folders: [] },
      ],
    });
    sent.push({ method: "GET", path });
    return Promise.resolve({ version: 7, body: "saved text" });
  },
  apiSend: (method: string, path: string, body?: unknown) => {
    sent.push({ method, path, body });
    if (rejectSave) return Promise.reject(new FakeApiError());
    return Promise.resolve({});
  },
  apiDownload: () => Promise.resolve(),
}));

mock.module("../IndexProvider", () => ({
  useIndex: () => ({ index: null, refresh: () => Promise.resolve() }),
}));

const { default: NewEngram } = await import("./NewEngram");

function renderNewEngram(address = "/s/trip/new") {
  render(
    <MemoryRouter initialEntries={[address]}>
      <Routes>
        <Route path="/s/:space/new" element={<NewEngram />} />
        <Route path="/new" element={<NewEngram />} />
      </Routes>
    </MemoryRouter>,
  );
}

/** Type `value` into the path box. */
function type(value: string) {
  fireEvent.change(screen.getByLabelText("Path"), { target: { value } });
}

/** The Continue button. */
function submit(): HTMLButtonElement {
  return screen.getByText("Continue") as HTMLButtonElement;
}

beforeEach(() => {
  sent = [];
  rejectSave = false;
});

test("Home can create in a chosen writable space, preserving the path when switching", async () => {
  renderNewEngram("/new");
  const destination = await screen.findByRole("combobox", { name: "Space" });
  expect((destination as HTMLSelectElement).value).toBe("personal");
  expect(screen.queryByRole("option", { name: "club" })).toBeNull();
  type("packing list");
  fireEvent.change(destination, { target: { value: "trip" } });
  expect(screen.getByText("Everyone in trip can see what you add here.")).toBeTruthy();
  fireEvent.click(submit());
  expect(screen.queryByRole("combobox", { name: "Space" })).toBeNull();
  await writeBody("my packing list");
  fireEvent.click(screen.getByText("Save"));
  await waitFor(() => expect(sent.length).toBeGreaterThan(0));
  expect(sent[0]!.path).toBe("/api/engrams/trip/packing-list.md");
});

afterEach(cleanup);

test("an empty path cannot be submitted", () => {
  renderNewEngram();
  expect(submit().disabled).toBe(true);
});

test("a reserved path is refused with its reason, not silently", () => {
  renderNewEngram();
  type("meta/protocol");
  expect(submit().disabled).toBe(true);
  expect(screen.getByLabelText("Path").getAttribute("aria-invalid")).toBe(
    "true",
  );
  // The hint is aria-live, so the reason is announced rather than only seen.
  expect(document.querySelector(".ed-problem")).not.toBeNull();
});

test("a path that will be tidied says so before it is accepted", () => {
  renderNewEngram();
  type("packing list");
  expect(screen.getByText(/Will be created as/)).toBeDefined();
  expect(submit().disabled).toBe(false);
});

test("a bad path never reaches the editor", () => {
  renderNewEngram();
  type("meta/protocol");
  fireEvent.click(submit());
  expect(screen.getByText("New engram")).toBeDefined();
  // Still the path form, not the editor's body field.
  expect(screen.queryByLabelText("Body")).toBeNull();
});

test("continuing opens the editor for the chosen path", async () => {
  renderNewEngram();
  type("packing list");
  fireEvent.click(submit());
  expect(await screen.findByLabelText("Body")).toBeDefined();
});

test("the engram is saved under the normalized path, not what was typed", async () => {
  // The whole point of confirming a path first: the editor has no way to
  // rename, so this URL is the engram's identity from here on.
  renderNewEngram();
  type("packing list");
  fireEvent.click(submit());
  await writeBody("hi");
  fireEvent.click(screen.getByText("Save"));
  await waitFor(() => expect(sent.length).toBeGreaterThan(0));
  expect(sent[0]!.path).toBe("/api/engrams/trip/packing-list.md");
  // Version zero requires that the name is not already taken.
  expect(sent[0]!.body).toMatchObject({ expected_version: 0 });
});

test("a taken name keeps the draft and every retry asks only for creation", async () => {
  rejectSave = true;
  renderNewEngram();
  type("Boiler.md");
  fireEvent.click(submit());
  await writeBody("my unsaved text");
  fireEvent.click(screen.getByText("Save"));

  await waitFor(() =>
    expect(screen.getByText("an engram with this name already exists")).toBeDefined(),
  );
  expect((await bodyEditor()).state.doc.toString()).toBe("my unsaved text");
  expect(screen.queryByLabelText("Latest version (read-only)")).toBeNull();

  fireEvent.click(screen.getByText("Save"));
  await waitFor(() => expect(sent.length).toBe(2));
  expect(sent).toEqual([
    {
      method: "PUT",
      path: "/api/engrams/trip/boiler.md",
      body: {
        body: "my unsaved text",
        title: "",
        tags: [],
        message: "",
        expected_version: 0,
      },
    },
    sent[0]!,
  ]);
});


test("creating inside a folder passes it with the first save", async () => {
  renderNewEngram("/s/trip/new?folder=papers");
  await screen.findByText("Papers");
  type("packing list");
  fireEvent.click(submit());
  await writeBody("Tickets and passports");
  fireEvent.click(screen.getByText("Save"));
  await waitFor(() => expect(sent.some((request) => request.method === "PUT")).toBe(true));
  expect(sent.find((request) => request.method === "PUT")!.body).toMatchObject({ folder_id: "papers", expected_version: 0 });
});

test("a deleted folder in the address cannot become creation at the space root", async () => {
  renderNewEngram("/s/trip/new?folder=gone");
  await screen.findByRole("alert");
  expect((screen.getByRole("button", { name: "Continue" }) as HTMLButtonElement).disabled).toBe(true);
});
