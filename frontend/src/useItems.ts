/** The one list, from `/api/items`: engrams, files and artifacts together. */

import { useEffect, useRef, useState } from "react";

import { ApiError, apiGet } from "./api";
import { fileRef, type LibraryFile } from "./libraryFile";
import type { Tagged } from "./tags";
import type { ArtifactMeta, EngramMeta } from "./types";
import { FOLDERS_CHANGED } from "./useFolders";

export type ItemKind = "engram" | "artifact" | "file";
/** A smaller list: made this week, or an engram not opened for a month. */
export type ItemOnly = "new" | "unused";
export type ItemSort = "newest" | "oldest" | "name";

type ListedEngram = { space: string; folder?: { id: string; name: string; path: string } | null } & Pick<EngramMeta, "path" | "title" | "description" | "tags" | "updated">;

/** One thing in the list, under the name of its kind, and where a search found it. */
export type Item = {
  match: "name" | "tag" | "description" | "path" | "text" | null;
  /** The page of a file where a search found it. */
  page: number | null;
} & (
  | { kind: "engram"; engram: ListedEngram }
  | { kind: "artifact"; artifact: ArtifactMeta }
  | { kind: "file"; file: LibraryFile }
);

export interface Listing {
  total: number;
  kind_counts: Record<ItemKind, number>;
  items: Item[];
}

/** How many the list starts with, and how many more each time. */
const PAGE = 50;
/** The most the server returns at once. */
const PAGE_MAX = 200;

/** How the server names one thing, for instance to tag it; unique in the list. */
export function refOf(item: Item): string {
  switch (item.kind) {
    case "engram":
      return `${item.engram.space}/${item.engram.path}`;
    case "artifact":
      return `${item.artifact.space}/artifact/${item.artifact.artifact}`;
    case "file":
      return fileRef(item.file);
  }
}

/** The part that all kinds have, whatever the kind. */
export function thingOf(item: Item): ListedEngram | ArtifactMeta | LibraryFile {
  return item.kind === "engram" ? item.engram : item.kind === "artifact" ? item.artifact : item.file;
}

export interface Asked {
  /** Empty for every space. */
  space: string;
  /** A folder's id, `unsorted`, or empty. */
  folder: string;
  kind: ItemKind | "";
  only?: ItemOnly | "";
  query: string;
  sort: ItemSort;
  /** False while nobody looks at the list; then it is not loaded. */
  wanted?: boolean;
  /** Browse immediate members without duplicating descendants. */
  direct?: boolean;
}

/**
 * Load the list, and again after a change to the folders or what is in them.
 *
 * @returns the answer; retained during refresh, cleared for a different destination
 */
export function useItems({ space, folder, kind, only = "", query, sort, wanted = true, direct = false }: Asked) {
  const [listing, setListing] = useState<Listing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  // Counts what was asked, so an answer to an older question is dropped.
  const latest = useRef(0);
  const shown = useRef(0);
  shown.current = listing?.items.length ?? 0;
  const reloading = useRef(0);
  const previous = useRef("");
  const requestKey = JSON.stringify([space, folder, kind, only, query, sort, wanted, direct]);

  function fetchPage(offset: number, limit: number): Promise<Listing> {
    const params = new URLSearchParams({ limit: String(limit), offset: String(offset), sort });
    if (query) params.set("q", query);
    if (space) params.set("space", space);
    if (folder) params.set("folder", folder);
    if (direct) params.set("scope", "direct");
    if (kind) params.set("kind", kind);
    if (only) params.set("only", only);
    return apiGet<Listing>(`/api/items?${params}`);
  }

  function ask(offset: number, limit: number, settle: (found: Listing) => void) {
    const mine = ++latest.current;
    setLoading(true);
    fetchPage(offset, limit)
      .then((found) => {
        if (mine !== latest.current) return;
        settle(found);
        setError(null);
        setLoading(false);
      })
      .catch((problem: unknown) => {
        // A 401 is already on its way to the login page.
        if (mine !== latest.current || (problem instanceof ApiError && problem.status === 401)) return;
        setError(problem instanceof ApiError ? problem.message : "Could not load the list.");
        setLoading(false);
      });
  }

  useEffect(() => {
    if (!wanted) {
      // The next list has another name, under which this one must not stand.
      setListing(null);
      setError(null);
      return;
    }
    // After a change the list keeps its length, so the reader keeps their place.
    const again = revision !== reloading.current && previous.current === requestKey;
    previous.current = requestKey;
    reloading.current = revision;
    if (!again) { setListing(null); setError(null); }
    ask(0, again ? Math.min(Math.max(shown.current, PAGE), PAGE_MAX) : PAGE, setListing);
    return () => {
      latest.current += 1;
    };
  }, [space, folder, kind, only, query, sort, wanted, direct, revision]);

  const reload = () => setRevision((value) => value + 1);
  useEffect(() => {
    window.addEventListener(FOLDERS_CHANGED, reload);
    return () => window.removeEventListener(FOLDERS_CHANGED, reload);
  }, []);

  /** Add the next page; something new since then can shift a row into it again. */
  function showMore() {
    if (!listing) return;
    ask(listing.items.length, PAGE, (next) =>
      setListing((now) => {
        const before = now?.items ?? [];
        const known = new Set(before.map(refOf));
        return { ...next, items: [...before, ...next.items.filter((item) => !known.has(refOf(item)))] };
      }),
    );
  }

  /**
   * Put changed tags in the list as it stands, so nothing moves or goes.
   *
   * A thing that lost a tag may no longer match a search; then the list loads again.
   */
  function showTags(tagged: Tagged[]) {
    const now = new Map(tagged.map((each) => [each.ref, each.tags]));
    const lost = listing?.items.some((item) => {
      const tags = now.get(refOf(item));
      return tags && thingOf(item).tags?.some((tag) => !tags.includes(tag));
    });
    if (lost && query) reload();
    setListing(
      (current) =>
        current && {
          ...current,
          items: current.items.map((item) => {
            const tags = now.get(refOf(item));
            return tags ? ({ ...item, [item.kind]: { ...thingOf(item), tags } } as Item) : item;
          }),
        },
    );
  }

  return { listing, error, loading, showMore, showTags, reload };
}
