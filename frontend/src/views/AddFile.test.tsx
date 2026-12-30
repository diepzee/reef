/** The page behind the link an assistant gives to add a file. */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import type { FileFolder } from "../useFolders";
import { wholeApi } from "../testApi";

let sent: Array<{ path: string; form: FormData }> = [];
let spaces: Array<{ space: string; writable: boolean; folders: FileFolder[] }> = [];
let failed = false;

mock.module("../api", () => ({
  ...wholeApi,
  apiGet: () =>
    failed ? Promise.reject(new Error("offline")) : Promise.resolve({
      spaces,
      max_file_bytes: 1000,
    }),
  apiUpload: async (path: string, form: FormData) => {
    sent.push({ path, form });
    return { key: "k1", text: "read" };
  },
}));
mock.module("../IndexProvider", () => ({
  useIndex: () => ({ index: { spaces: [{ alias: "trip" }, { alias: "club" }] }, error: null }),
}));

const { default: AddFile } = await import("./AddFile");

/** Open the page with these details after the `#`. */
function visit(hash: string) {
  render(
    <MemoryRouter initialEntries={[`/add${hash}`]}>
      <Routes>
        <Route path="/add" element={<AddFile />} />
      </Routes>
    </MemoryRouter>,
  );
}

const LINK = "#space=trip&description=Auto%20%26%20brand%2C%202027&engram=car.md&folder=House%2FPapers&tag=car&tag=insurance";
const text = () => document.body.textContent ?? "";

beforeEach(() => {
  sent = [];
  failed = false;
  spaces = [
    { space: "personal", writable: true, folders: [] },
    { space: "trip", writable: true, folders: [] },
    { space: "club", writable: false, folders: [] },
  ];
  window.sessionStorage.clear();
});
afterEach(cleanup);

test("the PDF entry survives choosing, cancelling and retrying an upload", async () => {
  visit("?entry=guide-pdf");
  await screen.findByRole("button", { name: "Choose files" });
  const choose = () => fireEvent.change(screen.getByLabelText("Choose files"), {
    target: { files: [new File(["Synthetic plan"], "synthetic.txt", { type: "text/plain" })] },
  });
  choose();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(sent).toEqual([]);
  expect(screen.getByText("Use an existing file or save a fact instead").getAttribute("href")).toBe("/connect?entry=guide-pdf");
  choose();
  fireEvent.click(screen.getByRole("button", { name: "Add 1 file" }));
  await screen.findByRole("heading", { name: "1 file added to personal" });
  expect(screen.getByText("Ask about your file").getAttribute("href")).toBe("/connect?entry=guide-pdf");
});

test("what the assistant filled in goes along with the chosen file", async () => {
  visit(LINK);
  fireEvent.click(await screen.findByRole("button", { name: "Choose file" }));
  expect(sent).toEqual([]);
  const file = new File(["x"], "policy.pdf", { type: "application/pdf" });
  fireEvent.change(screen.getByLabelText("Choose files"), { target: { files: [file] } });
  expect((screen.getByRole("textbox") as HTMLTextAreaElement).value).toBe("Auto & brand, 2027");
  fireEvent.click(screen.getByRole("button", { name: "Add 1 file" }));
  await waitFor(() => expect(text()).toContain("Go back to your assistant"));
  expect(sent[0]!.path).toBe("/api/spaces/trip/files");
  expect([...sent[0]!.form.entries()].filter(([name]) => name !== "file").map(([name, value]) => [name, String(value)])).toEqual([
    ["description", "Auto & brand, 2027"],
    ["folder", "House/Papers"],
    ["engram", "car.md"],
    ["tags", "car"],
    ["tags", "insurance"],
  ]);
});

test("the details survive signing in, and are gone after the visit", async () => {
  // Signing in leaves the page without unmounting it, and comes back without the hash.
  window.sessionStorage.setItem("reef.addFile", LINK.slice(1));
  visit("");
  await screen.findByRole("button", { name: "Choose file" });
  expect(text()).toContain("Auto & brand, 2027");
  cleanup();
  visit("");
  await screen.findByRole("combobox", { name: "Space" });
  expect(text()).not.toContain("Auto & brand, 2027");
});

test("Home uploads default to personal and keep their chosen destination until closed", async () => {
  visit("");
  const destination = await screen.findByRole("combobox", { name: "Space" }) as HTMLSelectElement;
  expect(destination.value).toBe("personal");
  expect(screen.queryByRole("option", { name: "club" })).toBeNull();
  fireEvent.change(destination, { target: { value: "trip" } });
  expect(text()).toContain("Everyone in trip can see");
  fireEvent.change(screen.getByLabelText("Choose files"), {
    target: { files: [new File(["x"], "policy.pdf", { type: "application/pdf" })] },
  });
  expect(destination.disabled).toBe(true);
  expect(sent).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Add 1 file" }));
  await screen.findByRole("heading", { name: "1 file added to trip" });
  expect(sent[0]!.path).toBe("/api/spaces/trip/files");
  expect(text()).not.toContain("Go back to your assistant");
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(destination.disabled).toBe(false);
});

test("without personal, the person must choose rather than defaulting to sharing", async () => {
  spaces = spaces.filter((entry) => entry.space !== "personal");
  visit("");
  expect((await screen.findByRole("combobox") as HTMLSelectElement).value).toBe("");
  expect(screen.queryByRole("button", { name: "Choose files" })).toBeNull();
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "trip" } });
  expect(screen.getByRole("button", { name: "Choose files" })).toBeTruthy();
});

test("unavailable spaces have a recovery action, and read-only spaces offer no upload", async () => {
  failed = true;
  visit("");
  await screen.findByRole("alert");
  expect(screen.queryByRole("button", { name: "Choose files" })).toBeNull();
  failed = false;
  spaces = spaces.map((entry) => ({ ...entry, writable: false }));
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByText("You have no spaces where you can add things.");
  expect(screen.queryByRole("button", { name: "Choose files" })).toBeNull();
});

test("the details are kept as soon as the page opens", () => {
  visit(LINK);
  expect(window.sessionStorage.getItem("reef.addFile")).toBe(LINK.slice(1));
});

test("a space one cannot add to says so, and offers no button", async () => {
  visit("#space=club&description=x");
  await waitFor(() => expect(text()).toContain("You can read club, but not add to it."));
  cleanup();
  visit("#space=nowhere&description=x");
  expect(text()).toContain("You have no space called nowhere.");
  expect(screen.queryByRole("button", { name: "Choose file" }) === null).toBe(true);
});


test("Home files keep the selected folder and switching space clears it", async () => {
  spaces[0]!.folders = [{ id: "papers", name: "Papers", path: "House/Papers", parent_id: null, depth: 1, file_count: 0, total_file_count: 0, artifact_count: 0, total_artifact_count: 0 }];
  visit("");
  const space = await screen.findByRole("combobox", { name: "Space" });
  const folder = screen.getByRole("combobox", { name: "Folder" }) as HTMLSelectElement;
  fireEvent.change(folder, { target: { value: "papers" } });
  fireEvent.change(space, { target: { value: "trip" } });
  expect(folder.value).toBe("");
  expect(screen.queryByRole("option", { name: "House/Papers" })).toBeNull();
  fireEvent.change(space, { target: { value: "personal" } });
  expect(folder.value).toBe("");
  fireEvent.change(folder, { target: { value: "papers" } });
  fireEvent.click(screen.getByRole("button", { name: "Choose files" }));
  fireEvent.change(screen.getByLabelText("Choose files"), { target: { files: [new File(["x"], "note.txt")] } });
  expect(folder.disabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Add 1 file" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]!.form.get("folder_id")).toBe("papers");
});

test("a removed destination stays visible and keeps files waiting for upload", async () => {
  spaces[0]!.folders = [{ id: "papers", name: "Papers", path: "House/Papers", parent_id: null, depth: 1, file_count: 0, total_file_count: 0, artifact_count: 0, total_artifact_count: 0 }];
  visit("");
  const folder = await screen.findByRole("combobox", { name: "Folder" }) as HTMLSelectElement;
  fireEvent.change(folder, { target: { value: "papers" } });
  fireEvent.click(screen.getByRole("button", { name: "Choose files" }));
  fireEvent.change(screen.getByLabelText("Choose files"), { target: { files: [new File(["x"], "note.txt")] } });
  spaces[0]!.folders = [];
  window.dispatchEvent(new window.Event("reef:folders-changed"));
  await screen.findByText("This folder is no longer available. Choose another folder.");
  expect(folder.value).toBe("papers");
  expect(screen.getByRole("heading", { name: "Add to personal / House/Papers" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Add 1 file" })).toBeTruthy();
  expect(sent).toEqual([]);
});
