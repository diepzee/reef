/** Adding files: what is sent, when, and what the person sees of it. */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

import { wholeApi } from "../testApi";

let sent: Array<{ path: string; form: FormData }> = [];
let answer: (form: FormData) => unknown = () => ({ key: "k1", text: "not_read" });
let limit: number | undefined = 1000;
let storage: { used_bytes: number; limit_bytes: number; remaining_bytes: number; owned_spaces: string[] } | undefined;

mock.module("../api", () => ({
  ...wholeApi,
  apiGet: (path: string) =>
    Promise.resolve(
      path === "/api/folders"
        ? { spaces: [], max_file_bytes: limit, storage }
        : { total: 0, kind_counts: { engram: 0, artifact: 0, file: 0 }, items: [] },
    ),
  apiUpload: async (path: string, form: FormData) => {
    sent.push({ path, form });
    return answer(form);
  },
}));

const { useAddFiles } = await import("./AddFiles");
type Place = import("./AddFiles").Place;

/** A page that offers adding files. */
function Page({ place, mayAdd = true }: { place: Place; mayAdd?: boolean }) {
  const { choose, panel } = useAddFiles(place, mayAdd);
  return (
    <>
      <button onClick={choose}>Files</button>
      {panel}
    </>
  );
}

const named = (name: string, size = 3) => new File(["x".repeat(size)], name, { type: "application/pdf" });

/** Choose files as the system's file chooser would hand them over. */
function choose(...files: File[]) {
  fireEvent.change(screen.getByLabelText("Choose files"), { target: { files } });
}

/** Drop files on the page. */
function drop(...files: File[]) {
  const event = new window.Event("drop", { bubbles: true, cancelable: true });
  Object.assign(event, { dataTransfer: { types: ["Files"], items: [], files } });
  window.dispatchEvent(event);
}

const text = () => document.body.textContent ?? "";
/** The fields of a form that was sent, without the file itself. */
const fields = (form: FormData) =>
  [...form.entries()].filter(([name]) => name !== "file").map(([name, value]) => [name, String(value)]);

beforeEach(() => {
  sent = [];
  limit = 1000;
  storage = undefined;
  answer = () => ({ key: "k1", text: "not_read" });
});
afterEach(cleanup);

test("nothing is sent before the person says so, and then it goes where they were", async () => {
  render(<Page place={{ space: "trip", folder: "House/Papers" }} />);
  choose(named("lease.pdf"));
  expect(screen.getByRole("heading", { name: "Add to trip / House/Papers" })).toBeTruthy();
  expect(text()).toContain("Everyone in trip can see what you add here.");
  expect(sent).toEqual([]);
  fireEvent.change(screen.getByRole("textbox"), { target: { value: " The lease " } });
  fireEvent.click(screen.getByRole("button", { name: "Add 1 file" }));
  await waitFor(() => expect(text()).toContain("1 file added to trip"));
  expect(sent[0]!.path).toBe("/api/spaces/trip/files");
  expect(fields(sent[0]!.form)).toEqual([["description", "The lease"], ["folder", "House/Papers"]]);
  expect((sent[0]!.form.get("file") as File).name).toBe("lease.pdf");
});

test("a personal space has no others to warn about", () => {
  render(<Page place={{ space: "personal" }} />);
  choose(named("lease.pdf"));
  expect(text()).not.toContain("Everyone");
});

test("a file over the limit is named before it is sent, and does not hold up the rest", async () => {
  limit = 1_000_000;
  render(<Page place={{ space: "personal" }} />);
  // The limit comes with the folders.
  await new Promise((resolve) => setTimeout(resolve, 0));
  choose(named("film.mov", 1_000_001), named("lease.pdf"));
  expect(text()).toContain("Too large: Reef keeps files up to 1 MB");
  fireEvent.click(screen.getByRole("button", { name: "Add 1 file" }));
  await waitFor(() => expect(text()).toContain("It can be found by its name"));
  expect(sent.map(({ form }) => (form.get("file") as File).name)).toEqual(["lease.pdf"]);
});

test("the server's 100 MB ceiling admits a whole original and refuses one byte over", async () => {
  limit = 100_000_000;
  render(<Page place={{ space: "personal" }} />);
  await new Promise((resolve) => setTimeout(resolve, 0));
  // File-picker metadata suffices here; backend tests send all 100 MB.
  const original = named("original.mp4");
  const oversized = named("oversized.mp4");
  Object.defineProperty(original, "size", { value: limit });
  Object.defineProperty(oversized, "size", { value: limit + 1 });
  choose(original, oversized);
  expect(text()).toContain("Too large: Reef keeps files up to 100 MB");
  fireEvent.click(screen.getByRole("button", { name: "Add 1 file" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect((sent[0]!.form.get("file") as File).name).toBe("original.mp4");
});

test("one failure does not stop the next file, and can be tried again", async () => {
  answer = (form) => {
    if ((form.get("file") as File).name === "a.pdf") throw new TypeError("Failed to fetch");
    return { key: "k2", text: "read" };
  };
  render(<Page place={{ space: "personal" }} />);
  choose(named("a.pdf"), named("b.pdf"));
  fireEvent.click(screen.getByRole("button", { name: "Add 2 files" }));
  await waitFor(() => expect(text()).toContain("Ready to ask about"));
  expect(text()).toContain("Check your connection and try again");
  answer = () => ({ key: "k1", text: "read" });
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(text()).toContain("2 files added to personal"));
  expect(sent.map(({ form }) => (form.get("file") as File).name)).toEqual(["a.pdf", "b.pdf", "a.pdf"]);
});

test("the server's own reason is shown", async () => {
  answer = () => {
    throw new wholeApi.ApiError(403, "read_only", "You can read this space, but not change it.");
  };
  render(<Page place={{ space: "trip" }} />);
  choose(named("a.pdf"));
  fireEvent.click(screen.getByRole("button", { name: "Add 1 file" }));
  await waitFor(() => expect(text()).toContain("You can read this space, but not change it."));
});

test("files can be dropped by who may add them, and by nobody else", async () => {
  const { unmount } = render(<Page place={{ space: "trip" }} />);
  drop(named("a.pdf"), named(".DS_Store"));
  await waitFor(() => expect(screen.getByRole("button", { name: "Add 1 file" })).toBeTruthy());
  unmount();
  render(<Page place={{ space: "trip" }} mayAdd={false} />);
  drop(named("a.pdf"));
  await new Promise((resolve) => setTimeout(resolve, 20));
  expect(screen.queryByRole("button", { name: "Add 1 file" }) === null).toBe(true);
});

test("walking to another space drops files that were only chosen", () => {
  const { rerender } = render(<Page place={{ space: "personal" }} />);
  choose(named("a.pdf"));
  rerender(<Page place={{ space: "trip" }} />);
  expect(screen.queryByRole("button", { name: "Add 1 file" }) === null).toBe(true);
});

test("a file that is still being sent keeps going where it was meant for", async () => {
  let arrive: (kept: unknown) => void = () => {};
  answer = () => new Promise((resolve) => { arrive = resolve; });
  const { rerender } = render(<Page place={{ space: "personal" }} />);
  choose(named("a.pdf"), named("b.pdf"));
  fireEvent.click(screen.getByRole("button", { name: "Add 2 files" }));
  await waitFor(() => expect(sent.length).toBe(1));
  rerender(<Page place={{ space: "trip" }} />);
  arrive({ key: "k1", text: "read" });
  await waitFor(() => expect(sent.length).toBe(2));
  expect(sent[1]!.path).toBe("/api/spaces/personal/files");
  arrive({ key: "k2", text: "read" });
  await waitFor(() => expect(text()).toContain("2 files added to personal"));
});

test("a file chosen elsewhere never joins files that failed for another space", async () => {
  answer = () => {
    throw new TypeError("Failed to fetch");
  };
  const { rerender } = render(<Page place={{ space: "trip" }} />);
  choose(named("a.pdf"));
  fireEvent.click(screen.getByRole("button", { name: "Add 1 file" }));
  await waitFor(() => expect(text()).toContain("Check your connection"));
  expect(screen.getByRole("status").textContent).toContain("1 not added");
  rerender(<Page place={{ space: "personal" }} />);
  choose(named("private.pdf"));
  expect(text()).not.toContain("private.pdf");
  expect(screen.getByRole("alert").textContent).toContain("Finish or close the files for trip first.");
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  choose(named("private.pdf"));
  expect(screen.getByRole("heading", { name: "Add to personal" })).toBeTruthy();
});

test("the description that came with a link is for the first file only", async () => {
  render(<Page place={{ space: "personal", description: "The policy" }} />);
  choose(named("a.pdf"));
  fireEvent.click(screen.getByRole("button", { name: "Add 1 file" }));
  await waitFor(() => expect(text()).toContain("1 file added"));
  choose(named("b.pdf"));
  expect((screen.getByRole("textbox") as HTMLTextAreaElement).value).toBe("");
});

test("leaving while a file is being sent asks first", async () => {
  let arrive: (kept: unknown) => void = () => {};
  answer = () => new Promise((resolve) => { arrive = resolve; });
  render(<Page place={{ space: "personal" }} />);
  choose(named("a.pdf"));
  const leaves = () => window.dispatchEvent(new window.Event("beforeunload", { cancelable: true }));
  expect(leaves()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Add 1 file" }));
  await waitFor(() => expect(leaves()).toBe(false));
  arrive({ key: "k1", text: "read" });
  await waitFor(() => expect(leaves()).toBe(true));
});


test("uploads show remaining capacity only for spaces the account owns", async () => {
  storage = { used_bytes: 660_000_000, limit_bytes: 5_000_000_000, remaining_bytes: 4_340_000_000, owned_spaces: ["personal"] };
  const page = render(<Page place={{ space: "personal" }} />);
  choose(named("lease.pdf"));
  await screen.findByText("4.34 GB available in your account.");
  page.rerender(<Page place={{ space: "trip" }} />);
  choose(named("shared.pdf"));
  await screen.findByText("This uses the space owner’s storage allowance.");
  expect(text()).not.toContain("4.34 GB");
});
