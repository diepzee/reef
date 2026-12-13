/**
 * The outline of an engram being read: its headings, which sections are
 * folded, and which one the reader is in.
 *
 * Everything here is a pure function over plain data, so the reading view
 * only has to wire it to the DOM. A section is a heading plus everything up
 * to the next heading of the same or a higher level, which is what folding
 * hides and what a jump has to unfold.
 *
 * Folds are remembered per engram in localStorage, reached through
 * `window.localStorage` and wrapped in try/catch — same discipline as
 * `spaceFolds`. Without storage the folds still work; they just do not
 * survive a reload.
 */

/** One heading of the engram, as the table of contents lists it. */
export interface OutlineEntry {
  /** Unique within the engram; the heading's element id and URL fragment. */
  id: string;
  /** 1 to 6, for `<h1>` to `<h6>`. */
  level: number;
  text: string;
}

/** The least a fold needs to know about a block of the body. */
export type FoldBlock =
  | { kind: "heading"; id: string; level: number }
  | { kind: "content" };

/** The table of contents only earns its space from this many headings. */
export const OUTLINE_MIN_HEADINGS = 3;

const KEY_PREFIX = "reef.engram.folds:";

/**
 * Turn heading text into a URL-fragment-friendly id.
 *
 * :param text: the heading's plain text
 * :returns: lower-case words joined by hyphens; `"section"` if nothing is left
 */
export function slugify(text: string): string {
  const slug = text
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, "-")
    .replace(/^-+|-+$/g, "");
  return slug || "section";
}

/**
 * Give every heading an id that is unique within the engram.
 *
 * A repeated heading gets `-2`, `-3`, … in reading order, so ids stay stable
 * as long as the headings above them do.
 *
 * :param headings: the engram's headings in reading order
 * :returns: one entry per heading, in the same order
 */
export function buildOutline(
  headings: ReadonlyArray<{ level: number; text: string }>,
): OutlineEntry[] {
  const taken = new Set<string>();
  return headings.map(({ level, text }) => {
    const base = slugify(text);
    let id = base;
    for (let n = 2; taken.has(id); n += 1) {
      id = `${base}-${n}`;
    }
    taken.add(id);
    return { id, level, text };
  });
}

/**
 * Drop the blocks that a folded heading hides.
 *
 * A folded heading itself stays; what goes is everything after it up to the
 * next heading of the same or a higher level.
 *
 * :param blocks: the body's blocks in reading order
 * :param folded: ids of the folded headings
 * :returns: the blocks still showing, in order
 */
export function visibleBlocks<T extends FoldBlock>(
  blocks: readonly T[],
  folded: ReadonlySet<string>,
): T[] {
  let hidingBelow: number | null = null;
  return blocks.filter((block) => {
    if (block.kind === "content") return hidingBelow === null;
    if (hidingBelow !== null && block.level > hidingBelow) return false;
    hidingBelow = folded.has(block.id) ? block.level : null;
    return true;
  });
}

/**
 * Fold a heading that is open, or unfold one that is folded.
 *
 * :param folded: ids of the folded headings, treated as immutable
 * :param id: the heading to toggle
 * :returns: the updated set
 */
export function toggleFold(folded: ReadonlySet<string>, id: string): Set<string> {
  const next = new Set(folded);
  if (!next.delete(id)) next.add(id);
  return next;
}

/**
 * Unfold a heading and every section it sits inside, so a jump lands on
 * something the reader can see.
 *
 * :param outline: the engram's headings in reading order
 * :param folded: ids of the folded headings, treated as immutable
 * :param id: the heading being jumped to
 * :returns: the updated set; `folded` itself if nothing had to change
 */
export function revealHeading(
  outline: readonly OutlineEntry[],
  folded: ReadonlySet<string>,
  id: string,
): ReadonlySet<string> {
  const index = outline.findIndex((entry) => entry.id === id);
  if (index < 0) return folded;
  const open = [id];
  let level = outline[index]!.level;
  for (let i = index - 1; i >= 0 && level > 1; i -= 1) {
    const entry = outline[i]!;
    if (entry.level < level) {
      open.push(entry.id);
      level = entry.level;
    }
  }
  if (!open.some((entry) => folded.has(entry))) return folded;
  const next = new Set(folded);
  for (const entry of open) next.delete(entry);
  return next;
}

/**
 * Which heading the reader is in: the last one at or above the reading line.
 *
 * :param tops: each showing heading's distance from the top of the viewport,
 *     in reading order
 * :param line: how far down the viewport a heading counts as reached
 * :returns: that heading's id, or `null` above the first heading
 */
export function activeHeading(
  tops: ReadonlyArray<{ id: string; top: number }>,
  line: number,
): string | null {
  let active: string | null = null;
  for (const { id, top } of tops) {
    if (top > line) break;
    active = id;
  }
  return active;
}

/**
 * Read the folds remembered for one engram.
 *
 * :param space: the engram's space alias
 * :param path: the engram's path
 * :param outline: the engram's current headings; a remembered id that no
 *     longer matches one is dropped
 * :returns: ids of the folded headings; empty if nothing is stored or
 *     storage cannot be read
 */
export function loadFolds(
  space: string,
  path: string,
  outline: readonly OutlineEntry[],
): Set<string> {
  try {
    const raw = window.localStorage.getItem(`${KEY_PREFIX}${space}/${path}`);
    const parsed: unknown = raw ? JSON.parse(raw) : null;
    if (!Array.isArray(parsed)) return new Set();
    const known = new Set(outline.map((entry) => entry.id));
    return new Set(
      parsed.filter((id): id is string => typeof id === "string" && known.has(id)),
    );
  } catch {
    // Private-mode Safari throws on access, and a half-written value throws
    // in the parse. Either way the reader just gets an unfolded engram.
    return new Set();
  }
}

/**
 * Remember one engram's folds. An engram with nothing folded stores nothing.
 *
 * :param space: the engram's space alias
 * :param path: the engram's path
 * :param folded: ids of the folded headings
 */
export function saveFolds(space: string, path: string, folded: ReadonlySet<string>): void {
  try {
    const key = `${KEY_PREFIX}${space}/${path}`;
    if (folded.size === 0) {
      window.localStorage.removeItem(key);
    } else {
      window.localStorage.setItem(key, JSON.stringify([...folded]));
    }
  } catch {
    // Storage being unavailable costs persistence across reloads, not the
    // fold itself — that lives in component state either way.
  }
}
