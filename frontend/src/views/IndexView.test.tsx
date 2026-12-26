/**
 * The whole-reef index: every space, its engrams, and how they link.
 *
 * The paths are the load-bearing part. An engram path can contain anything a
 * title can, so a link built without encoding sends the reader somewhere
 * else entirely — and an index is exactly where that would go unnoticed,
 * because nobody reads every row.
 */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

let index: unknown = null;
let error: string | null = null;

mock.module("../IndexProvider", () => ({
  useIndex: () => ({ rawIndex: index, error, refresh: () => Promise.resolve() }),
}));

const { default: IndexView } = await import("./IndexView");

function renderIndex(path = "/index") {
  render(
    <MemoryRouter initialEntries={[path]}>
      <IndexView />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  error = null;
  index = {
    spaces: [
      {
        alias: "trip",
        version: 4,
        engrams: [
          {
            path: "packing.md",
            title: "Packing",
            tags: ["gear"],
            references: [],
            size: 1234,
            updated: "2026-08-13T10:00:00Z",
          },
        ],
        attachments: [],
      },
    ],
  };
});

afterEach(cleanup);

test("a space in the address is the only one shown, and open", () => {
  const { spaces } = index as { spaces: object[] };
  index = { spaces: [...spaces, { ...spaces[0], alias: "home" }] };
  renderIndex("/index?space=trip");
  expect(screen.queryByText("home")).toBeNull();
  expect(screen.getByText("trip").closest("details")!.open).toBe(true);
  expect(screen.getByText("Show all spaces").getAttribute("href")).toBe("/index");
});

test("a space that is not there is named", () => {
  renderIndex("/index?space=typo");
  expect(screen.getByText("You have no space called typo.")).toBeDefined();
});

test("each space links to itself and lists its engrams", () => {
  renderIndex();
  expect(screen.getByText("trip").getAttribute("href")).toBe("/s/trip");
  expect(screen.getByText("Packing").getAttribute("href")).toBe(
    "/s/trip/engram/packing.md",
  );
});

test("a space with nothing in it says so rather than looking broken", () => {
  index = { spaces: [{ alias: "trip", engrams: [], attachments: [] }] };
  renderIndex();
  expect(screen.getByText("No engrams.")).toBeDefined();
});

test("tags are shown against their engram", () => {
  renderIndex();
  expect(screen.getByText("gear")).toBeDefined();
});

test("an index that failed to load reports it", () => {
  index = null;
  error = "could not load the index";
  renderIndex();
  expect(screen.getByText("could not load the index")).toBeDefined();
});

test("it offers the way back", () => {
  renderIndex();
  expect(document.querySelector(".index-back")).not.toBeNull();
});

test("spaces start collapsed and can be expanded and collapsed all at once", () => {
  renderIndex();
  const section = document.querySelector("details.index-space") as HTMLDetailsElement;
  expect(section.open).toBe(false);

  fireEvent.click(screen.getByRole("button", { name: "Expand all" }));
  expect(section.open).toBe(true);

  fireEvent.click(screen.getByRole("button", { name: "Collapse all" }));
  expect(section.open).toBe(false);
});
