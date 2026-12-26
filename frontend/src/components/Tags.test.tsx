/** Tags: as links, changed on one thing, and changed on several at once. */

import { afterEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { wholeApi } from "../testApi";

class FakeApiError extends Error {
  detail = "One thing holds at most 30 tags. Use fewer.";
}

let sent: unknown[] = [];
let answer: () => Promise<unknown>;
let used: unknown = {};

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: FakeApiError,
  apiGet: () => Promise.resolve({ tags: used }),
  apiSend: (method: string, path: string, body: unknown) => {
    sent.push({ method, path, body });
    return answer();
  },
}));

const { TagEditor, TagLinks, TagMany } = await import("./Tags");
const { tagSearch } = await import("../tags");

afterEach(() => {
  sent = [];
  used = {};
  cleanup();
});

/** The tags a field offers. */
function offered() {
  return [...document.querySelectorAll("datalist option")].map((each) => each.getAttribute("value"));
}

function Editing({ mayWrite = true }: { mayWrite?: boolean }) {
  const [tags, setTags] = useState(["car"]);
  return (
    <MemoryRouter>
      <TagEditor thing="team/file/k" space="team" tags={tags} mayWrite={mayWrite} onChange={setTags} />
    </MemoryRouter>
  );
}

test("a tag links to everything that has it", () => {
  render(<MemoryRouter><TagLinks tags={["home & car", "a", "b"]} most={2} /></MemoryRouter>);
  const links = screen.getAllByRole("link");
  expect(links.map((link) => link.getAttribute("href"))).toEqual(["/tags?tag=home+%26+car", "/tags?tag=a"]);
  expect(screen.getByText("+1").title).toBe("b");
});

test("a tag of several words is searched for in quotes", () => {
  expect(tagSearch("car")).toBe("#car");
  expect(tagSearch("home insurance")).toBe('#"home insurance"');
});

test("adds and removes a tag, and shows what the server kept", async () => {
  render(<Editing />);
  answer = () => Promise.resolve({ tagged: [{ ref: "team/file/k", tags: ["car", "insurance"] }] });
  const field = screen.getByLabelText<HTMLInputElement>("Add a tag");
  fireEvent.change(field, { target: { value: "#insurance,house" } });
  fireEvent.click(screen.getByRole("button", { name: "Add" }));
  expect(await screen.findByRole("link", { name: "insurance" })).toBeTruthy();
  expect(field.value).toBe("");
  answer = () => Promise.resolve({ tagged: [{ ref: "team/file/k", tags: ["insurance"] }] });
  fireEvent.click(screen.getByRole("button", { name: "Remove tag car" }));
  await waitFor(() => expect(screen.queryByRole("link", { name: "car" }) === null).toBe(true));
  expect(sent).toEqual([
    { method: "POST", path: "/api/tags", body: { refs: ["team/file/k"], add: ["#insurance", "house"] } },
    { method: "POST", path: "/api/tags", body: { refs: ["team/file/k"], remove: ["car"] } },
  ]);
});

test("a refused tag stays in the field, with the reason", async () => {
  render(<Editing />);
  answer = () => Promise.reject(new FakeApiError());
  const field = screen.getByLabelText<HTMLInputElement>("Add a tag");
  fireEvent.change(field, { target: { value: "one more" } });
  fireEvent.click(screen.getByRole("button", { name: "Add" }));
  expect((await screen.findByRole("alert")).textContent).toContain("at most 30 tags");
  expect(field.value).toBe("one more");
});

test("offers the tags of that space, without those it has", async () => {
  used = { team: ["insurance", "Car"], personal: ["mine"] };
  render(<Editing />);
  fireEvent.focus(screen.getByLabelText("Add a tag"));
  await waitFor(() => expect(offered()).toEqual(["insurance"]));
});

test("a reader sees the tags and cannot change them", () => {
  render(<Editing mayWrite={false} />);
  expect(screen.getByRole("link", { name: "car" })).toBeTruthy();
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
});

test("several are tagged, or lose a tag, in one request", async () => {
  used = { team: ["insurance"], personal: ["insurance", "mine"] };
  const done = mock(() => {});
  render(
    <TagMany what="file" things={["team/file/a", "personal/file/b"]} spaces={["team", "personal"]} onDone={done} onCancel={() => {}} />,
  );
  await waitFor(() => expect(offered()).toEqual(["insurance", "mine"]));
  const add = screen.getByRole<HTMLButtonElement>("button", { name: "Add tag" });
  expect(add.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Tag"), { target: { value: "insurance" } });
  answer = () => Promise.resolve({ tagged: [] });
  fireEvent.click(add);
  await waitFor(() => expect(done).toHaveBeenCalledTimes(1));
  cleanup();
  render(<TagMany what="file" things={["team/file/a"]} spaces={["team"]} onDone={done} onCancel={() => {}} />);
  fireEvent.change(screen.getByLabelText("Tag"), { target: { value: "old" } });
  fireEvent.click(screen.getByRole("button", { name: "Remove tag" }));
  await waitFor(() => expect(done).toHaveBeenCalledTimes(2));
  expect(sent).toEqual([
    { method: "POST", path: "/api/tags", body: { refs: ["team/file/a", "personal/file/b"], add: ["insurance"] } },
    { method: "POST", path: "/api/tags", body: { refs: ["team/file/a"], remove: ["old"] } },
  ]);
});
