/** The page with everything that has one tag. */

import { afterEach, expect, mock, test } from "bun:test";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { wholeApi } from "../testApi";

let asked: string[] = [];
let refreshed = 0;
let files: unknown = { total: 0, files: [] };

const engram = (path: string, tags: string[]) => ({
  path, title: path, tags, description: "", updated: "2026-12-24T07:08:29", size: 1, version: 1,
  last_editor: null, references: [],
});

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: class extends Error {},
  apiGet: (path: string) => {
    asked.push(path);
    if (path === "/api/artifacts") {
      return Promise.resolve({
        artifacts: [
          { artifact: "a1", space: "team", title: "Costs", artifact_kind: "svg", description: "", version: 1, updated_at: "2026-12-24T07:08:29", tags: ["home insurance"] },
          { artifact: "a2", space: "team", title: "Route", artifact_kind: "svg", description: "", version: 1, updated_at: "2026-12-24T07:08:29", tags: [] },
        ],
      });
    }
    return Promise.resolve(files);
  },
}));

const index = {
  version: "1",
  spaces: [
    {
      alias: "team", version: 1, attachments: [],
      engrams: [engram("yes.md", ["Home Insurance"]), engram("no.md", ["home"])],
    },
  ],
};
const refresh = () => {
  refreshed += 1;
  return Promise.resolve();
};
mock.module("../IndexProvider", () => ({
  useIndex: () => ({ index, rawIndex: index, error: null, refresh }),
}));

const { default: Tagged } = await import("./Tagged");

const file = (key: string, tags: string[]) => ({
  space: "team", key, filename: `${key}.pdf`, mime: "application/pdf", size: 1, description: "",
  added: "2026-12-24T07:08:29", text_status: "read", pages: 1, engram: null, dropped: false, tags,
});

function show(tag: string) {
  render(
    <MemoryRouter initialEntries={[`/tags?${new URLSearchParams({ tag })}`]}>
      <Tagged />
    </MemoryRouter>,
  );
}

afterEach(() => {
  asked = [];
  cleanup();
});

test("shows the engrams, files and artifacts that have it", async () => {
  files = { total: 60, files: [file("policy", ["home insurance", "car"])] };
  show("home insurance");
  expect(await screen.findByRole("link", { name: "policy.pdf" })).toBeTruthy();
  expect(screen.getByRole("link", { name: /yes\.md/ })).toBeTruthy();
  expect(screen.queryByRole("link", { name: /no\.md/ })).toBeNull();
  expect(screen.getByRole("link", { name: /Costs/ })).toBeTruthy();
  expect(screen.queryByRole("link", { name: /Route/ })).toBeNull();
  expect(asked).toContain("/api/files?q=%23%22home+insurance%22&limit=50");
  // The index in memory may be older than the tag that was clicked.
  expect(refreshed).toBe(1);
  // The rest is on the page of the files, with the same search.
  const rest = screen.getByRole("link", { name: "Show all 60 in Files" });
  expect(rest.getAttribute("href")).toBe("/files?q=%23%22home+insurance%22");
});

test("a tag nothing has shows nothing, not files with the word in their text", async () => {
  files = { total: 1, files: [file("letter", [])] };
  show("gone");
  expect(await screen.findByText("Nothing you can see has this tag.")).toBeTruthy();
  expect(screen.queryByRole("link", { name: "letter.pdf" })).toBeNull();
});
