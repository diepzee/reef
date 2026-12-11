/**
 * Tests the Spaces view preference round-trip against jsdom's real
 * `window.localStorage` — junk and absent values fall back to `"graph"`.
 */

import { beforeEach, expect, test } from "bun:test";

import { getSpacesView, setSpacesView } from "./spacesView";

beforeEach(() => {
  window.localStorage.clear();
});

test("defaults to graph", () => {
  expect(getSpacesView()).toBe("graph");
});

test("round-trips list", () => {
  setSpacesView("list");
  expect(getSpacesView()).toBe("list");
});

test("round-trips grid", () => {
  setSpacesView("grid");
  expect(getSpacesView()).toBe("grid");
});

test("round-trips back to graph", () => {
  setSpacesView("list");
  setSpacesView("graph");
  expect(getSpacesView()).toBe("graph");
});

test("ignores junk stored values", () => {
  window.localStorage.setItem("reef.spacesView", "carousel");
  expect(getSpacesView()).toBe("graph");
});
