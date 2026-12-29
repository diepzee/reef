/** The page behind the link an assistant gives to add a file. */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { wholeApi } from "../testApi";

let sent: Array<{ path: string; form: FormData }> = [];

mock.module("../api", () => ({
  ...wholeApi,
  apiGet: () =>
    Promise.resolve({
      spaces: [
        { space: "trip", writable: true, folders: [] },
        { space: "club", writable: false, folders: [] },
      ],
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
  window.sessionStorage.clear();
});
afterEach(cleanup);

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
  expect(text()).toContain("This link is not complete");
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
