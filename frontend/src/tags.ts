/** Tags in the app: where a click on one goes, how to search for it, and changing them. */

import { apiSend } from "./api";

/** Home, searching for everything that has a tag. */
export function tagHref(tag: string): string {
  return `/?${new URLSearchParams({ q: tagSearch(tag) })}`;
}

/** What to type in a search to find exactly this tag. */
export function tagSearch(tag: string): string {
  return /\s/.test(tag) ? `#"${tag}"` : `#${tag}`;
}

/** Say whether a thing has a tag, whatever the capitals. */
export function hasTag(tags: string[] | undefined, tag: string): boolean {
  return (tags ?? []).some((each) => each.toLowerCase() === tag.toLowerCase());
}

/** One thing after a change, by the reference it was asked for with. */
export interface Tagged {
  ref: string;
  tags: string[];
}

/**
 * Add and remove tags on several things at once, all or nothing.
 *
 * @param refs what to tag: `team/file/<key>` or `team/artifact/<id>`
 */
export async function changeTags(
  refs: string[],
  change: { add?: string[]; remove?: string[] },
): Promise<Tagged[]> {
  return (await apiSend<{ tagged: Tagged[] }>("POST", "/api/tags", { refs, ...change })).tagged;
}
