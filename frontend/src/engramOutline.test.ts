/**
 * Tests the reading view's outline logic: heading ids, what a fold hides,
 * what a jump unfolds, which heading is current, and the fold memory against
 * jsdom's real `window.localStorage` (see `testSetup.ts`).
 */

import { afterEach, beforeEach, expect, test } from "bun:test";

import {
  activeHeading,
  buildOutline,
  loadFolds,
  revealHeading,
  saveFolds,
  slugify,
  toggleFold,
  visibleBlocks,
  type FoldBlock,
} from "./engramOutline";

const KEY = "reef.engram.folds:trip/packing.md";

/** `h:<id>:<level>` is a heading, anything else is content. */
function blocks(...specs: string[]): Array<FoldBlock & { name: string }> {
  return specs.map((spec) => {
    const [kind, id, level] = spec.split(":");
    return kind === "h"
      ? { kind: "heading", id: id!, level: Number(level), name: id! }
      : { kind: "content", name: spec };
  });
}

function showing(folded: string[], ...specs: string[]): string[] {
  return visibleBlocks(blocks(...specs), new Set(folded)).map((block) => block.name);
}

const OUTLINE = buildOutline([
  { level: 1, text: "Trip" },
  { level: 2, text: "Packing" },
  { level: 3, text: "Woollens" },
  { level: 2, text: "Route" },
]);

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  window.localStorage.clear();
});

test("slugs are lower-case words joined by hyphens", () => {
  expect(slugify("Packing list (2026)")).toBe("packing-list-2026");
  expect(slugify("  Écoute & café  ")).toBe("écoute-café");
  expect(slugify("!!!")).toBe("section");
});

test("repeated headings get distinct ids in reading order", () => {
  const outline = buildOutline([
    { level: 2, text: "Notes" },
    { level: 2, text: "Notes" },
    { level: 3, text: "notes" },
    { level: 2, text: "Notes 2" },
  ]);
  expect(outline.map((entry) => entry.id)).toEqual([
    "notes",
    "notes-2",
    "notes-3",
    "notes-2-2",
  ]);
});

test("nothing folded shows every block", () => {
  expect(showing([], "intro", "h:a:2", "one", "h:b:2", "two")).toEqual([
    "intro",
    "a",
    "one",
    "b",
    "two",
  ]);
});

test("a fold hides up to the next heading of the same level", () => {
  expect(showing(["a"], "intro", "h:a:2", "one", "h:b:2", "two")).toEqual([
    "intro",
    "a",
    "b",
    "two",
  ]);
});

test("a fold hides deeper headings and their content too", () => {
  expect(showing(["a"], "h:a:2", "one", "h:a1:3", "deep", "h:b:2", "two")).toEqual([
    "a",
    "b",
    "two",
  ]);
});

test("a fold ends at a higher-level heading", () => {
  expect(showing(["a1"], "h:a:2", "h:a1:3", "deep", "h:top:1", "after")).toEqual([
    "a",
    "a1",
    "top",
    "after",
  ]);
});

test("a folded heading inside a folded section stays hidden and ends nothing early", () => {
  expect(
    showing(["a", "a1"], "h:a:2", "h:a1:3", "deep", "h:a2:3", "deep2", "h:b:2", "two"),
  ).toEqual(["a", "b", "two"]);
});

test("the last fold runs to the end of the engram", () => {
  expect(showing(["b"], "h:a:2", "one", "h:b:2", "two", "h:b1:4", "three")).toEqual([
    "a",
    "one",
    "b",
  ]);
});

test("toggling folds, then unfolds, without touching the original set", () => {
  const start = new Set(["a"]);
  expect([...toggleFold(start, "b")]).toEqual(["a", "b"]);
  expect([...toggleFold(start, "a")]).toEqual([]);
  expect([...start]).toEqual(["a"]);
});

test("a jump unfolds the heading and every section around it", () => {
  const folded = new Set(["trip", "packing", "woollens", "route"]);
  expect([...revealHeading(OUTLINE, folded, "woollens")]).toEqual(["route"]);
});

test("a jump leaves sibling and unrelated folds alone", () => {
  const folded = new Set(["packing", "woollens"]);
  expect([...revealHeading(OUTLINE, folded, "route")]).toEqual(["packing", "woollens"]);
});

test("a jump that needs no unfolding returns the same set", () => {
  const folded = new Set(["route"]);
  expect(revealHeading(OUTLINE, folded, "woollens")).toBe(folded);
  expect(revealHeading(OUTLINE, folded, "no-such-heading")).toBe(folded);
});

test("an earlier, deeper heading is not an ancestor", () => {
  const outline = buildOutline([
    { level: 3, text: "Deep" },
    { level: 2, text: "Later" },
  ]);
  const folded = new Set(["deep"]);
  expect(revealHeading(outline, folded, "later")).toBe(folded);
});

test("the current heading is the last one at or above the reading line", () => {
  const tops = [
    { id: "a", top: -400 },
    { id: "b", top: 60 },
    { id: "c", top: 300 },
  ];
  expect(activeHeading(tops, 80)).toBe("b");
  expect(activeHeading(tops, 59)).toBe("a");
});

test("there is no current heading above the first one", () => {
  expect(activeHeading([{ id: "a", top: 200 }], 80)).toBeNull();
  expect(activeHeading([], 80)).toBeNull();
});

test("folds round-trip per engram", () => {
  saveFolds("trip", "packing.md", new Set(["packing", "route"]));
  expect([...loadFolds("trip", "packing.md", OUTLINE)]).toEqual(["packing", "route"]);
  expect([...loadFolds("trip", "other.md", OUTLINE)]).toEqual([]);
});

test("nothing folded stores nothing", () => {
  saveFolds("trip", "packing.md", new Set(["packing"]));
  saveFolds("trip", "packing.md", new Set());
  expect(window.localStorage.getItem(KEY)).toBeNull();
});

test("a remembered fold for a heading that is gone is dropped", () => {
  window.localStorage.setItem(KEY, JSON.stringify(["packing", "renamed-away", 7]));
  expect([...loadFolds("trip", "packing.md", OUTLINE)]).toEqual(["packing"]);
});

test("malformed stored folds fall back to nothing folded", () => {
  for (const raw of ["not json", '{"packing":true}', '"packing"', "null"]) {
    window.localStorage.setItem(KEY, raw);
    expect([...loadFolds("trip", "packing.md", OUTLINE)]).toEqual([]);
  }
});

test("storage that throws costs the memory, not the page", () => {
  const original = Object.getOwnPropertyDescriptor(window, "localStorage");
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    get() {
      throw new Error("denied");
    },
  });
  try {
    expect([...loadFolds("trip", "packing.md", OUTLINE)]).toEqual([]);
    expect(() => saveFolds("trip", "packing.md", new Set(["packing"]))).not.toThrow();
  } finally {
    // jsdom may define it on the prototype, in which case removing the
    // throwing own property is what restores it.
    delete (window as unknown as Record<string, unknown>).localStorage;
    if (original) Object.defineProperty(window, "localStorage", original);
    window.localStorage.clear();
  }
});
