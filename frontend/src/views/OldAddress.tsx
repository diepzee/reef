/**
 * Leads the addresses of the pages that each showed one kind (`/index`,
 * `/files`, `/artifacts`) or one tag (`/tags`) to the same things in the one
 * list. People have them in bookmarks, engrams and messages.
 */

import { Navigate, useSearchParams } from "react-router-dom";

import { tagHref } from "../tags";
import type { ItemKind } from "../useItems";

export default function OldAddress({ kind }: { kind?: ItemKind }) {
  const [params] = useSearchParams();
  const tag = params.get("tag");
  if (tag) return <Navigate to={tagHref(tag)} replace />;

  const space = params.get("space");
  const next = new URLSearchParams();
  const folder = space && params.get("folder");
  // Those pages showed files and artifacts of a folder together.
  if (folder) next.set("folder", folder);
  else if (kind) next.set("kind", kind);
  const query = params.get("q");
  if (query) next.set("q", query);
  const page = space ? `/s/${encodeURIComponent(space)}` : "/";
  return <Navigate to={next.size > 0 ? `${page}?${next}` : page} replace />;
}
