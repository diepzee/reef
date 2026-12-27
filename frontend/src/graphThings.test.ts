import { expect, test } from "bun:test";

import { KINDS, graphSpaces, keptSpaces, matching, type GraphExtras, type GraphFilters } from "./graphThings";
import type { SpaceIndex } from "./types";

function engram(path: string, references: { space: string; path: string }[] = [], tags: string[] = []) {
  return { path, title: path.replace(".md", ""), description: "", tags, references };
}

const INDEX = [
  {
    alias: "home",
    engrams: [
      engram("boiler.md", [{ space: "home", path: "energy.md" }, { space: "work", path: "plan.md" }], ["heating"]),
      engram("energy.md", [{ space: "home", path: "boiler.md" }, { space: "home", path: "gone.md" }]),
      engram("alone.md", [{ space: "home", path: "alone.md" }]),
    ],
  },
  { alias: "work", engrams: [engram("plan.md")] },
] as unknown as SpaceIndex[];

const EXTRAS: GraphExtras = {
  artifacts: [
    {
      space: "home", artifact: "a1", title: "Energy per month", description: "", tags: [],
      links: [{ path: "energy.md", how: "made" }, { path: "boiler.md", how: "text" }],
    },
  ],
  files: [
    {
      space: "home", key: "attachments/f1", filename: "warranty.pdf", mime: "application/pdf",
      description: "Until 2029", tags: [], links: [{ path: "boiler.md", how: "made" }],
    },
  ],
  loose: 3,
  used: ["home/boiler.md", "home/file/attachments/f1"],
};

const ALL: GraphFilters = { search: "", kinds: new Set(KINDS), space: "", minLinks: 0, usedLately: false };
const spaces = graphSpaces(INDEX, EXTRAS);
const paths = (filters: Partial<GraphFilters>) =>
  keptSpaces(spaces, { ...ALL, ...filters }).flatMap((space) => space.things.map((thing) => thing.path));
const found = (filters: Partial<GraphFilters>) => {
  const refs = matching(spaces, { ...ALL, ...filters }, EXTRAS.used);
  return refs && [...refs];
};

test("engrams, artifacts and files stand together in their space", () => {
  expect(spaces.map((space) => space.things.map((thing) => [thing.kind, thing.title]))).toEqual([
    [
      ["engram", "boiler"],
      ["engram", "energy"],
      ["engram", "alone"],
      ["artifact", "Energy per month"],
      ["file", "warranty.pdf"],
    ],
    [["engram", "plan"]],
  ]);
});

test("links count once per pair, both ways, and only to what is there", () => {
  expect(spaces[0]!.things.map((thing) => thing.links)).toEqual([4, 2, 0, 2, 1]);
  expect(spaces[1]!.things[0]!.links).toBe(1);
});

test("a source or an attachment is told apart from a link in a text", () => {
  expect(spaces[0]!.things[3]!.references.map((reference) => reference.made)).toEqual([true, false]);
});

test("without the extras the graph has its engrams", () => {
  expect(graphSpaces(INDEX, null).flatMap((space) => space.things)).toHaveLength(4);
});

test("kind, space and number of links leave things out", () => {
  expect(paths({ kinds: new Set(["file"]) })).toEqual(["file/attachments/f1"]);
  expect(paths({ space: "work" })).toEqual(["plan.md"]);
  expect(paths({ minLinks: 2 })).toEqual(["boiler.md", "energy.md", "artifact/a1"]);
});

test("a search and Used lately say what stands out, together what both find", () => {
  expect(found({})).toBeNull();
  expect(found({ search: "energy" })).toEqual(["home/energy.md", "home/artifact/a1"]);
  expect(found({ search: "#heating" })).toEqual(["home/boiler.md"]);
  expect(found({ search: "2029" })).toEqual(["home/file/attachments/f1"]);
  expect(found({ usedLately: true })).toEqual(["home/boiler.md", "home/file/attachments/f1"]);
  expect(found({ usedLately: true, search: "boiler" })).toEqual(["home/boiler.md"]);
});

test("a search does not look in the address of a file or an artifact", () => {
  expect(found({ search: "attachments" })).toEqual([]);
  expect(found({ search: "a1" })).toEqual([]);
});
