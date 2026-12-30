/**
 * Everything in one place, whatever its kind: a search box, the kinds, and one
 * list. The page of a space shows its own things with it, and Home everything.
 *
 * What is searched for and which kind is chosen stand in the address, so the
 * back button and a shared link lead to the same list.
 */

import { useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import type { LibraryFile } from "../libraryFile";
import { fileRef } from "../libraryFile";
import { moveTo, startDrag, type Moving } from "../moves";
import { announceFoldersChanged, folderSeenFrom, useFolders, type FolderSpace } from "../useFolders";
import { refOf, thingOf, useItems, type Item, type ItemKind, type ItemOnly, type ItemSort } from "../useItems";
import { FilePreview } from "./FilePreview";
import { FolderPreview } from "./FolderState";
import { FolderRows, UnfiledHeading } from "./FolderRows";
import { ItemRow } from "./ItemRow";
import { Menu, MenuCaret, MenuItem } from "./Menu";
import { MoveTo } from "./MoveTo";
import { TagMany } from "./Tags";

const KINDS: ReadonlyArray<{ value: ItemKind; label: string }> = [
  { value: "engram", label: "Engrams" },
  { value: "artifact", label: "Artifacts" },
  { value: "file", label: "Files" },
];

const SORTS: ReadonlyArray<{ value: ItemSort; label: string }> = [
  { value: "newest", label: "Newest first" },
  { value: "oldest", label: "Oldest first" },
  { value: "name", label: "By name" },
];

/** What `?list=` in the address can ask for, on a page that starts with something else. */
export type ListName = "all" | ItemOnly;
const LISTS: readonly ListName[] = ["all", "new", "unused"];

/** Typing pauses this long before the list is asked for again. */
const PAUSE_MS = 200;

/**
 * The words in the box and those in the address, which follow after a pause.
 *
 * @param starts whether the page has something else to start with
 */
function useTyped(starts: boolean): [typed: string, type: (words: string) => void, asked: string] {
  const [params, setParams] = useSearchParams();
  const asked = params.get("q") ?? "";
  const [typed, setTyped] = useState(asked);
  const sent = useRef(asked);
  // The first words replace what the page starts with, so Back returns to that.
  const leaving = starts && !["q", "kind", "list"].some((name) => params.get(name));

  // A link or the back button changed the address; what was typed did not.
  useEffect(() => {
    if (asked === sent.current) return;
    sent.current = asked;
    setTyped(asked);
  }, [asked]);

  useEffect(() => {
    const words = typed.trim();
    if (words === sent.current.trim()) return;
    const timer = setTimeout(() => {
      sent.current = words;
      setParams((now) => {
        const next = new URLSearchParams(now);
        if (words) next.set("q", words);
        else next.delete("q");
        return next;
      }, { replace: !leaving });
    }, PAUSE_MS);
    return () => clearTimeout(timer);
  }, [typed, setParams, leaving]);

  return [typed, setTyped, asked.trim()];
}

export function ItemList({ space = "", folder = "", openedPath = "", what, actions, start, above, empty, tree, embedded = false, order }: {
  /** Empty for every space. */
  space?: string;
  /** A folder's id, `unsorted`, or empty. */
  folder?: string;
  /** The path of that folder. */
  openedPath?: string;
  /** What the search box searches, for its label. */
  what: string;
  /** Everyday actions, just below search, including while results load. */
  actions?: ReactNode;
  /** What stands below the search box until somebody searches or chooses a list. */
  start?: ReactNode;
  /** What stands between the kinds and the list. */
  above?: (shown: { query: string; kind: ItemKind | ""; list: ListName | "" }) => ReactNode;
  /** What to say where there is nothing at all. */
  empty: ReactNode;
  tree?: FolderSpace;
  embedded?: boolean;
  order?: ItemSort;
}) {
  const [params, setParams] = useSearchParams();
  const kind = KINDS.find((each) => each.value === params.get("kind"))?.value ?? "";
  const [typed, type, query] = useTyped(start !== undefined);
  const [ownSort, setSort] = useState<ItemSort>("newest");
  const sort = order ?? ownSort;
  const browsing = Boolean(tree) && !query && !kind;
  const children = browsing && tree!.folders.some((entry) => entry.parent_id === (folder === "unsorted" ? null : folder || null));
  const list = (start !== undefined && LISTS.find((each) => each === params.get("list"))) || "";
  const only = list === "all" ? "" : list;
  const starting = start !== undefined && !query && !kind && !list;
  const { listing, error, loading, showMore, showTags, reload } = useItems({
    space, folder, kind, only, query, sort, wanted: !starting, direct: browsing,
  });
  const { spaces: folderSpaces } = useFolders();

  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [doing, setDoing] = useState<"move" | "tag" | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const localPreview = useState<string | null>(null);
  const [previewRef, setPreviewRef] = useContext(FolderPreview) ?? localPreview;

  const items = listing?.items ?? [];
  const writable = new Set(folderSpaces.filter((each) => each.writable).map((each) => each.space));
  // Only what is on screen can be changed: a search must not hide a choice.
  const chosen = items.filter((item) => selected.has(refOf(item)));

  function clearSelection() {
    setSelected(new Set());
    setDoing(null);
  }
  useEffect(() => {
    clearSelection();
    setProblem(null);
    setPreviewRef(null);
  }, [space, folder, kind, only, query, browsing]);

  const nothingChosen = chosen.length === 0;
  useEffect(() => {
    if (nothingChosen) setDoing(null);
  }, [nothingChosen]);

  function choose(next: ItemKind | "") {
    setParams((now) => {
      const changed = new URLSearchParams(now);
      if (next) changed.set("kind", next);
      else changed.delete("kind");
      // Without this the page would go back to what it starts with.
      if (start !== undefined && !next && !query && !list) changed.set("list", "all");
      return changed;
    }, { replace: true });
  }

  function toggle(ref: string) {
    setSelected((previous) => {
      const next = new Set(previous);
      if (!next.delete(ref)) next.add(ref);
      return next;
    });
  }

  const moving = (rows: Item[]): Moving => ({ refs: rows.map(refOf) });

  async function move(destination: string | null) {
    setBusy(true);
    setProblem(null);
    try {
      await moveTo(destination, moving(chosen));
      clearSelection();
    } catch (failure) {
      setProblem(failure instanceof Error ? failure.message : "Could not move this.");
    } finally {
      setBusy(false);
      // Refresh after a refusal too: another writer may have changed the selection.
      announceFoldersChanged();
    }
  }

  const files = items.flatMap((item) => (item.kind === "file" ? [item] : []));
  const at = files.findIndex((item) => refOf(item) === previewRef);
  const previewed = files[at];
  const step = (by: number) => {
    const next = files[at + by];
    if (next) setPreviewRef(refOf(next));
  };
  const stepRef = useRef(step);
  stepRef.current = step;
  const previewing = previewed !== undefined;

  useEffect(() => {
    if (!previewing) return;
    /** Arrow keys walk the files and Escape closes, unless a field has the keys. */
    function onKey(event: KeyboardEvent) {
      const target = event.target as Partial<HTMLElement> | null;
      if (target?.closest?.("input, select, textarea, .files-preview-text")) return;
      if (event.key === "Escape") setPreviewRef(null);
      else if (event.key === "ArrowDown") stepRef.current(1);
      else if (event.key === "ArrowUp") stepRef.current(-1);
      else return;
      event.preventDefault();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [previewing]);

  const place = folder ? tree?.folders.find((entry) => entry.id === folder) : null;
  const counts = browsing && tree && folder !== "unsorted" ? {
    file: place ? place.total_file_count : tree.total_files,
    artifact: place ? place.total_artifact_count : tree.total_artifacts,
    engram: place ? (place.total_engram_count ?? 0) : (tree.total_engrams ?? 0),
  } : listing?.kind_counts;
  const everything = counts && counts.engram + counts.artifact + counts.file;
  // Home shows what others shared apart from this list, so a miss is about one's own spaces.
  const here = space ? "here" : "in your spaces";
  const narrowed = query !== "" || kind !== "" || only !== "";

  const search = (
    <div className="items-search">
      <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true">
        <circle cx="7" cy="7" r="4.75" />
        <path d="m10.75 10.75 3 3" />
      </svg>
      <input
        type="search"
        aria-label={`Search ${what}`}
        placeholder={`Search ${what}`}
        value={typed}
        onChange={(event) => type(event.target.value)}
      />
    </div>
  );
  if (starting) return <div className="items">{search}{actions}{start}</div>;

  return (
    <div className={`items ${previewing ? "files-previewing" : ""} ${chosen.length > 0 ? "files-picking" : ""}`}>
      {!embedded && search}
      {actions}
      {!embedded && <div className="items-kinds" role="group" aria-label="Kind">
        {[{ value: "" as const, label: "All" }, ...KINDS].map((each) => (
          <button
            key={each.value}
            type="button"
            className="items-kind"
            aria-pressed={kind === each.value}
            onClick={() => choose(each.value)}
          >
            {each.label}{" "}
            {counts && <span className="items-count">{each.value ? counts[each.value] : everything}</span>}
          </button>
        ))}
      </div>}

      {above?.({ query, kind, list })}
      {!embedded && (browsing || items.length > 0) && <>
          <div className="items-order">
            {query ? (
              <span>Best match first</span>
            ) : (
              <Menu
                name={`${SORTS.find((each) => each.value === sort)!.label}, choose order`}
                label={<>{SORTS.find((each) => each.value === sort)!.label}<MenuCaret /></>}
              >
                {SORTS.map((each) => (
                  <MenuItem
                    key={each.value}
                    label={each.label}
                    checked={sort === each.value}
                    onSelect={() => setSort(each.value)}
                  />
                ))}
              </Menu>
            )}
          </div>
      </>}
      {browsing && tree && <FolderRows home={tree} folder={folder} sort={sort} embedded={embedded} />}

      {(problem ?? error) && (
        <div role="alert" className="notice">
          {problem ?? error}
          {error && <button type="button" onClick={reload}>Try again</button>}
        </div>
      )}

      {chosen.length > 0 && !doing && (
        <div className="files-move">
          <span>{chosen.length} selected</span>
          <button type="button" className="primary" disabled={busy} onClick={() => setDoing("move")}>
            Move to…
          </button>
          <button type="button" disabled={busy} onClick={() => setDoing("tag")}>
            Tag…
          </button>
          <button type="button" onClick={clearSelection}>
            Clear
          </button>
        </div>
      )}
      {chosen.length > 0 && doing === "tag" && (
        <TagMany
          things={chosen.map(refOf)}
          spaces={[...new Set(chosen.map((item) => thingOf(item).space))]}
          onDone={(tagged) => {
            showTags(tagged);
            clearSelection();
          }}
          onCancel={() => setDoing(null)}
        />
      )}
      {chosen.length > 0 && doing === "move" && (
        <MoveTo
          count={chosen.length}
          spaces={folderSpaces.filter((each) => chosen.every((item) => thingOf(item).space === each.space))}
          busy={busy}
          onMove={(destination) => void move(destination)}
          onCancel={() => setDoing(null)}
        />
      )}

      {!listing && loading && (
        <p role="status" className="muted">
          Loading…
        </p>
      )}
      <p role="status" className="sr-only">
        {listing && query && !loading ? `${listing.total} found ${here}` : ""}
      </p>
      {listing && !loading && !error && items.length === 0 && !children && (
        <div className="items-empty">{narrowed ? <p>Nothing {here} matches this.</p> : empty}</div>
      )}

      {browsing && !folder && children && tree && <UnfiledHeading home={tree} />}
      {items.length > 0 && (
        <section className={loading ? "items-loading" : ""} aria-busy={loading} aria-label={embedded ? `Items in ${what}` : "Everything here"}>
          <ul className="items-list">
            {items.map((item) => {
              const ref = refOf(item);
              const thing = thingOf(item);
              return (
                <ItemRow
                  key={ref}
                  item={item}
                  showSpace={space === ""}
                  folder={"folder" in thing ? folderSeenFrom(thing, folder, openedPath) : null}
                  open={ref === previewRef}
                  onPreview={(file: LibraryFile) => {
                    const next = fileRef(file);
                    setPreviewRef((now) => (now === next ? null : next));
                  }}
                  pick={
                    (item.kind !== "engram" || !item.engram.path.startsWith("meta/")) && writable.has(thing.space) && !busy
                      ? {
                          picked: selected.has(ref),
                          toggle: () => toggle(ref),
                          drag: (event) => startDrag(event, moving(selected.has(ref) ? chosen : [item])),
                          dragged: (event) => {
                            if (event.dataTransfer.dropEffect !== "none") clearSelection();
                          },
                        }
                      : undefined
                  }
                />
              );
            })}
          </ul>
          {items.length < listing!.total && (
            <div className="files-foot">
              <span className="files-foot-count muted">
                Showing {items.length} of {listing!.total}
              </span>
              <button type="button" onClick={showMore} disabled={loading}>
                {loading ? "Loading…" : "Show more"}
              </button>
            </div>
          )}
        </section>
      )}

      {previewed && (
        <FilePreview
          file={previewed.file}
          page={previewed.page}
          onClose={() => setPreviewRef(null)}
          onStep={step}
          onMove={
            writable.has(previewed.file.space) && !busy
              ? () => {
                  // On a phone the preview covers the form.
                  setPreviewRef(null);
                  setSelected(new Set([refOf(previewed)]));
                  setDoing("move");
                }
              : undefined
          }
          mayWrite={writable.has(previewed.file.space)}
          onTags={(tags) => showTags([{ ref: refOf(previewed), tags }])}
        />
      )}
    </div>
  );
}
