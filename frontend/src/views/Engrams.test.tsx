/** The page of all engrams: found by words and tags, per space, and led to safely. */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

let raw: any = null;
let error: string | null = null;

mock.module("../IndexProvider", () => ({
  useIndex: () => ({
    rawIndex: raw,
    index: raw && {
      ...raw,
      spaces: raw.spaces.map((space: any) => ({
        ...space,
        engrams: space.engrams.filter((engram: any) => !engram.path.startsWith("meta/")),
      })),
    },
    error,
    refresh: () => Promise.resolve(),
  }),
}));

const { default: Engrams } = await import("./Engrams");

function show(path = "/index") {
  render(<MemoryRouter initialEntries={[path]}><Engrams /></MemoryRouter>);
}

const engram = (path: string, title: string, updated: string, more = {}) => ({
  path, title, updated, description: "", tags: [], references: [], size: 1, version: 1, last_editor: null, ...more,
});
const titles = () => [...document.querySelectorAll(".page-row-title")].map((title) => title.textContent);
const find = (words: string) => fireEvent.change(screen.getByRole("searchbox"), { target: { value: words } });

beforeEach(() => {
  error = null;
  raw = {
    version: "1",
    spaces: [
      {
        alias: "trip", version: 1, attachments: [],
        engrams: [
          engram("packing.md", "Packing", "2026-08-13T10:00:00", { tags: ["gear"], description: "What goes in the bag" }),
          engram("rome 50%?.md", "", "2026-09-13T10:00:00"),
        ],
      },
      {
        alias: "my home", version: 1, attachments: [],
        engrams: [engram("bins.md", "Bins", "2026-07-13T10:00:00"), engram("meta/persona.md", "Persona", "2026-09-14T10:00:00")],
      },
    ],
  };
});
afterEach(cleanup);

test("engrams of all spaces stand together, newest first, each with a safe link", () => {
  show();
  expect(titles()).toEqual(["rome 50%?.md", "Packing", "Bins"]);
  expect(screen.getByText("rome 50%?.md").closest("a")!.getAttribute("href")).toBe("/s/trip/engram/rome%2050%25%3F.md");
  expect(document.querySelector(".list-total")!.textContent).toBe("3");
});

test("a search looks at the title, the description, the path and the tags", () => {
  show();
  for (const [words, found] of [["bag", "Packing"], ["#gear", "Packing"], ["BINS", "Bins"], ["bins.md", "Bins"]]) {
    find(words!);
    expect(titles()).toEqual([found!]);
  }
  find("nothing like it");
  expect(screen.getByText("No engram matches this.")).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
  expect(titles()).toHaveLength(3);
});

test("the space in the address is the only one shown, and gets the new engram", () => {
  show("/index?space=my%20home");
  expect(titles()).toEqual(["Bins"]);
  expect(screen.getByText("+ New engram").getAttribute("href")).toBe("/s/my%20home/new");
});

test("without a space, a new engram first asks in which", () => {
  show();
  fireEvent.click(screen.getByRole("button", { name: "New engram, choose space" }));
  expect(screen.getAllByRole("menuitem").map((item) => item.textContent)).toEqual(["trip", "my home"]);
});

test("Reef's own engrams stand apart, folded and not counted", () => {
  show();
  expect(screen.queryByText("Persona")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Reef's own" }));
  expect(screen.getByText("Persona").closest("a")!.getAttribute("href")).toBe("/s/my%20home/engram/meta/persona.md");
});

test("a search that finds only Reef's own shows them, and does not say there is nothing", () => {
  show();
  find("persona");
  expect(titles()).toEqual(["Persona"]);
  expect(screen.queryByText("No engram matches this.")).toBeNull();
});

test("what a search found by its path shows that path", () => {
  show();
  find("packing.md");
  expect(document.querySelector(".page-row-desc")!.textContent).toBe("packing.md");
  find("packing");
  expect(document.querySelector(".page-row-desc")!.textContent).toBe("What goes in the bag");
});

test("a long list starts with a part of it, and a search looks at all", () => {
  raw.spaces[0].engrams = Array.from({ length: 250 }, (_, at) => engram(`${at}.md`, `Note ${at}.`, "2026-08-13T10:00:00"));
  show("/index?space=trip");
  expect(titles()).toHaveLength(100);
  expect(document.querySelector(".list-total")!.textContent).toBe("250");
  fireEvent.click(screen.getByRole("button", { name: "Show more" }));
  expect(titles()).toHaveLength(200);
  find("Note 249.");
  expect(titles()).toEqual(["Note 249."]);
});

test("a space that is not there, an empty one and a failure each say so", () => {
  show("/index?space=typo");
  expect(screen.getByText("You have no space called typo.")).toBeDefined();
  cleanup();
  raw = { version: "1", spaces: [{ alias: "trip", version: 1, engrams: [], attachments: [] }] };
  show();
  expect(screen.getByText("No engrams yet.")).toBeDefined();
  cleanup();
  raw = null;
  error = "could not load the index";
  show();
  expect(screen.getByText("could not load the index")).toBeDefined();
});
