/** What the graph draws: engrams from the index, and what is connected to them. */

import { displayNameOf } from "./libraryFile";
import { matchesWords } from "./matchesWords";
import type { SpaceIndex } from "./types";
import type { ItemKind } from "./useItems";

/** A link to something else. `made`: made from it, or attached to it, rather than written in a text. */
export interface GraphReference {
  space: string;
  path: string;
  made?: boolean;
}

export interface GraphThing {
  kind: ItemKind;
  /** Its name in its space, as the server writes it: `<path>`, `artifact/<id>` or `file/<key>`. */
  path: string;
  title: string;
  description: string;
  tags: string[];
  references: GraphReference[];
  /** How many other things it is linked with, in or out, whatever the filters hide. */
  links: number;
}

export interface GraphSpace {
  alias: string;
  things: GraphThing[];
}

interface Linked {
  space: string;
  description: string;
  tags: string[];
  links: { path: string; how: "text" | "made" }[];
}

/** The answer of `/api/graph`. */
export interface GraphExtras {
  artifacts: (Linked & { artifact: string; title: string })[];
  files: (Linked & { key: string; filename: string; mime: string })[];
  /** How many files and artifacts are connected to nothing. */
  loose: number;
  /** What the reader used lately, each as `<space>/<path>`. */
  used: string[];
}

export interface GraphFilters {
  search: string;
  kinds: ReadonlySet<ItemKind>;
  /** Empty for every space. */
  space: string;
  minLinks: number;
  usedLately: boolean;
}

export const KINDS: readonly ItemKind[] = ["engram", "artifact", "file"];

/** Name a thing the same way in every space. */
export function thingRef(space: string, path: string): string {
  return `${space}/${path}`;
}

/** Put engrams, artifacts and files of each space together, and count their links. */
export function graphSpaces(spaces: SpaceIndex[], extras: GraphExtras | null): GraphSpace[] {
  const linked = (each: Linked) => ({
    description: each.description,
    tags: each.tags,
    references: each.links.map((link) => ({ space: each.space, path: link.path, made: link.how === "made" })),
    links: 0,
  });
  const all = spaces.map((space): GraphSpace => ({
    alias: space.alias,
    things: [
      ...space.engrams.map((engram): GraphThing => ({
        kind: "engram",
        path: engram.path,
        title: engram.title || engram.path,
        description: engram.description,
        tags: engram.tags,
        references: engram.references ?? [],
        links: 0,
      })),
      ...(extras?.artifacts ?? [])
        .filter((artifact) => artifact.space === space.alias)
        .map((artifact): GraphThing => ({
          kind: "artifact",
          path: `artifact/${artifact.artifact}`,
          title: artifact.title,
          ...linked(artifact),
        })),
      ...(extras?.files ?? [])
        .filter((file) => file.space === space.alias)
        .map((file): GraphThing => ({
          kind: "file",
          path: `file/${file.key}`,
          title: displayNameOf(file).text,
          ...linked(file),
        })),
    ],
  }));

  const neighbours = new Map<string, Set<string>>();
  for (const { alias, things } of all) {
    for (const thing of things) neighbours.set(thingRef(alias, thing.path), new Set());
  }
  for (const { alias, things } of all) {
    for (const thing of things) {
      const from = thingRef(alias, thing.path);
      for (const reference of thing.references) {
        const to = thingRef(reference.space, reference.path);
        if (to === from || !neighbours.has(to)) continue;
        neighbours.get(from)!.add(to);
        neighbours.get(to)!.add(from);
      }
    }
  }
  for (const { alias, things } of all) {
    for (const thing of things) thing.links = neighbours.get(thingRef(alias, thing.path))!.size;
  }
  // The index can miss an engram, such as one that steers the assistant. What
  // is only linked with that has no line to show.
  return all.map(({ alias, things }) => ({
    alias,
    things: things.filter((thing) => thing.kind === "engram" || thing.links > 0),
  }));
}

/** Leave out what the kinds, the space and the number of links hide. */
export function keptSpaces(spaces: GraphSpace[], { kinds, space, minLinks }: GraphFilters): GraphSpace[] {
  return spaces
    .filter(({ alias }) => !space || alias === space)
    .map(({ alias, things }) => ({
      alias,
      things: things.filter((thing) => kinds.has(thing.kind) && thing.links >= minLinks),
    }));
}

/**
 * Find what a search and "Used lately" let stand out.
 *
 * Every word must be in the name, the text, a tag or the name of the space;
 * `#car` asks for a tag.
 *
 * @returns the refs, or null when neither is on
 */
export function matching(
  spaces: GraphSpace[],
  { search, usedLately }: GraphFilters,
  used: readonly string[],
): Set<string> | null {
  if (!search.trim() && !usedLately) return null;
  const lately = new Set(used);
  return new Set(
    spaces.flatMap(({ alias, things }) =>
      things
        .filter((thing) => {
          // The address of a file or an artifact says nothing to a reader.
          const name = thing.kind === "engram" ? `${thing.path} ${thing.title}` : thing.title;
          return (
            matchesWords({ ...thing, title: `${alias} ${name}` }, search) &&
            (!usedLately || lately.has(thingRef(alias, thing.path)))
          );
        })
        .map((thing) => thingRef(alias, thing.path)),
    ),
  );
}
