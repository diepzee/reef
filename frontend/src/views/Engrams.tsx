/**
 * Every engram from every space, or from the one in the address; laid out as
 * the Files and the Artifacts page.
 *
 * It reads the index the assistant uses, which has no bodies, so a search
 * looks at titles, descriptions, tags and paths.
 */

import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { ListGroup, ListToolbar } from "../components/ListToolbar";
import { Menu, MenuCaret, MenuItem } from "../components/Menu";
import { ResourceLink } from "../components/ResourceLink";
import { TagLinks } from "../components/Tags";
import { useIndex } from "../IndexProvider";
import { relativeTime } from "../relativeTime";
import type { EngramMeta, IndexPayload } from "../types";
import { matchesWords } from "../useArtifacts";
import { dateBucketOf } from "./Files";

type Sort = "newest" | "oldest" | "name";
type Group = "date" | "space" | "none";
type Listed = EngramMeta & { space: string };

const SORTS: ReadonlyArray<{ value: Sort; label: string }> = [
  { value: "newest", label: "Newest" },
  { value: "oldest", label: "Oldest" },
  { value: "name", label: "Name" },
];

/** How many engrams the list starts with, and how many more each time. */
const PAGE = 100;

/** The heading over engrams under `meta/`, which steer the assistant. */
const OWN = "Reef's own";

/** The engrams of an index, each with its space. */
function listed(index: IndexPayload | null): Listed[] {
  return (index?.spaces ?? []).flatMap((space) => space.engrams.map((engram) => ({ ...engram, space: space.alias })));
}

const nameOf = (engram: Listed) => engram.title || engram.path;

function sorted(engrams: Listed[], sort: Sort): Listed[] {
  if (sort === "name") return [...engrams].sort((a, b) => nameOf(a).localeCompare(nameOf(b)));
  const way = sort === "newest" ? -1 : 1;
  return [...engrams].sort((a, b) => way * a.updated.localeCompare(b.updated));
}

/** Divide engrams over headings, in the order in which each first appears. */
function grouped(engrams: Listed[], group: Group): [string, Listed[]][] {
  if (group === "none") return [["", engrams]];
  const groups = new Map<string, Listed[]>();
  for (const engram of engrams) {
    const label = group === "space" ? engram.space : dateBucketOf(engram.updated).label;
    const found = groups.get(label);
    if (found) found.push(engram);
    else groups.set(label, [engram]);
  }
  const found = [...groups];
  return group === "space" ? found.sort(([a], [b]) => a.localeCompare(b)) : found;
}

/** What stands under the title: the path instead, when a search found only that. */
function explained(engram: Listed, search: string): string {
  const words = { ...engram, title: nameOf(engram) };
  return matchesWords(words, search) ? engram.description : engram.path;
}

function Rows({ engrams, showSpace, search }: { engrams: Listed[]; showSpace: boolean; search: string }) {
  return (
    <ul className="page-rows">
      {engrams.map((engram) => (
        <li key={`${engram.space}/${engram.path}`} className="page-row">
          <ResourceLink space={engram.space} path={engram.path} className="page-row-link">
            <span className="page-row-text">
              <span className="page-row-title">{nameOf(engram)}</span>
              <span className="page-row-desc">{explained(engram, search)}</span>
            </span>
            <span className="page-row-when">
              {showSpace && `${engram.space} · `}
              {relativeTime(engram.updated)}
            </span>
          </ResourceLink>
          <TagLinks tags={engram.tags} most={4} />
        </li>
      ))}
    </ul>
  );
}

/** Starts an engram in the space that is open, or first asks in which. */
function NewEngram({ spaces }: { spaces: string[] }) {
  const navigate = useNavigate();
  const to = (space: string) => `/s/${encodeURIComponent(space)}/new`;
  if (spaces.length === 1) return <Link to={to(spaces[0]!)} className="page-new">+ New engram</Link>;
  return (
    <Menu name="New engram, choose space" label={<>+ New engram<MenuCaret /></>} align="right">
      {spaces.map((space) => (
        <MenuItem key={space} label={space} onSelect={() => void navigate(to(space))} />
      ))}
    </Menu>
  );
}

export default function Engrams() {
  const { index, rawIndex, error, refresh } = useIndex();
  const [params, setParams] = useSearchParams();
  const [search, setSearch] = useState(params.get("q") ?? "");
  const [sort, setSort] = useState<Sort>("newest");
  const [groupChoice, setGroupChoice] = useState<Group | null>(null);
  const [folded, setFolded] = useState<Set<string>>(new Set());
  // Reef's own are not what somebody comes to look for, unless they search.
  const [ownChoice, setOwnChoice] = useState<boolean | null>(null);
  const [most, setMost] = useState(PAGE);

  // The index loads once for the whole app; an assistant may have written since.
  const arrivedLoaded = useRef(rawIndex !== null);
  useEffect(() => {
    if (arrivedLoaded.current) void refresh();
  }, [refresh]);

  const spaces = (index?.spaces ?? []).map((space) => space.alias);
  const space = params.get("space") ?? "";
  const unknown = index !== null && space !== "" && !spaces.includes(space);

  const fits = (engram: Listed) =>
    (!space || engram.space === space) &&
    matchesWords({ ...engram, description: `${engram.description} ${engram.path}` }, search);
  const all = listed(index);
  const shown = sorted(all.filter(fits), sort);
  const own = listed(rawIndex).filter((engram) => engram.path.startsWith("meta/") && fits(engram));

  const canGroupBySpace = spaces.length > 1 && !space;
  const group: Group =
    groupChoice === null || (groupChoice === "space" && !canGroupBySpace)
      ? sort === "name" ? "none" : "date"
      : groupChoice;
  const groups = shown.length > 0 ? grouped(shown.slice(0, most), group) : [];
  const ownOpen = ownChoice ?? search.trim() !== "";
  const allFolded = groups.length > 1 && groups.every(([label]) => folded.has(label));
  const filtering = search.trim() !== "" || space !== "";
  const showSpace = canGroupBySpace && group !== "space";

  function toggle(label: string) {
    setFolded((previous) => {
      const next = new Set(previous);
      if (!next.delete(label)) next.add(label);
      return next;
    });
  }

  return (
    <div className="files-page">
      <div className="list-head">
        <div className="list-title">
          <h1 className="list-title-plain">Engrams</h1>
          {index && <span className="list-total" aria-live="polite">{shown.length}</span>}
          {spaces.length > 0 && !unknown && (
            <div className="list-title-end">
              <NewEngram spaces={space ? [space] : spaces} />
            </div>
          )}
        </div>
      </div>

      {error && <div className="notice">{error}</div>}
      {!error && index === null && <p className="muted">Loading…</p>}
      {unknown && <div className="notice">You have no space called {space}.</div>}

      {index && (
        <ListToolbar
          what="engrams"
          query={search}
          search={setSearch}
          space={
            spaces.length > 1
              ? {
                  value: space,
                  choices: [
                    { value: "", label: "All spaces", count: all.length },
                    ...index.spaces.map((each) => ({ value: each.alias, label: each.alias, count: each.engrams.length })),
                  ],
                  choose: (name) => setParams(name ? { space: name } : {}),
                }
              : undefined
          }
          sort={{ value: sort, choices: SORTS, choose: (value) => setSort(value as Sort) }}
          group={{
            value: group,
            choices: [
              { value: "date", label: "Date" },
              ...(canGroupBySpace ? [{ value: "space", label: "Space" }] : []),
              { value: "none", label: "Nothing" },
            ],
            choose: (value) => setGroupChoice(value as Group),
          }}
          folding={
            groups.length > 1
              ? {
                  folded: allFolded,
                  toggle: () => setFolded(new Set(allFolded ? [] : groups.map(([label]) => label))),
                }
              : undefined
          }
          clear={
            filtering
              ? () => {
                  setSearch("");
                  if (space) setParams({});
                }
              : undefined
          }
        />
      )}

      {groups.map(([label, engrams]) => (
        <ListGroup
          key={label}
          label={label}
          folded={folded.has(label)}
          toggle={() => toggle(label)}
          aside={
            group === "space" && (
              <Link to={`/s/${encodeURIComponent(label)}`} className="list-group-link">
                Open space
              </Link>
            )
          }
        >
          <Rows engrams={engrams} showSpace={showSpace} search={search} />
        </ListGroup>
      ))}
      {shown.length > most && (
        <button type="button" onClick={() => setMost(most + PAGE)}>
          Show more
        </button>
      )}
      {index && !unknown && shown.length === 0 && (own.length === 0 || !search.trim()) && (
        <p className="muted">{search.trim() ? "No engram matches this." : "No engrams yet."}</p>
      )}
      {own.length > 0 && (
        <ListGroup label={OWN} folded={!ownOpen} toggle={() => setOwnChoice(!ownOpen)}>
          <Rows engrams={own} showSpace={canGroupBySpace} search={search} />
        </ListGroup>
      )}
    </div>
  );
}
