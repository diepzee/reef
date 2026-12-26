/** Every artifact from every space, plus those shared with you; laid out as the Files page. */

import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { apiSend } from "../api";
import { kindName } from "../artifactSvg";
import { ArtifactRows } from "../components/ArtifactRows";
import { SHARE_LEVEL_LABELS } from "../components/ArtifactShares";
import { ListGroup, ListToolbar } from "../components/ListToolbar";
import { MoveTo } from "../components/MoveTo";
import { TagMany } from "../components/Tags";
import { relativeTime } from "../relativeTime";
import type { ArtifactMeta } from "../types";
import { inFolder, matchesWords, useArtifacts } from "../useArtifacts";
import { announceFoldersChanged, useFolders } from "../useFolders";
import { useSharedArtifacts } from "../useSharedArtifacts";
import { FileFolders } from "./FileFolders";
import { dateBucketOf, folderSeenFrom } from "./Files";

type Sort = "newest" | "oldest" | "name";
type Group = "date" | "space" | "kind" | "none";

const SORTS: ReadonlyArray<{ value: Sort; label: string }> = [
  { value: "newest", label: "Newest" },
  { value: "oldest", label: "Oldest" },
  { value: "name", label: "Name" },
];

/** Put artifacts in order; the server sends them newest first. */
function sorted(artifacts: ArtifactMeta[], sort: Sort): ArtifactMeta[] {
  if (sort === "newest") return artifacts;
  if (sort === "oldest") return [...artifacts].reverse();
  return [...artifacts].sort((a, b) => a.title.localeCompare(b.title));
}

/** Divide artifacts over headings. Spaces and types go by name; dates keep the order of the list. */
function grouped(artifacts: ArtifactMeta[], group: Group): { label: string; artifacts: ArtifactMeta[] }[] {
  if (group === "none") return [{ label: "", artifacts }];
  const groups = new Map<string, ArtifactMeta[]>();
  for (const item of artifacts) {
    const label =
      group === "date"
        ? dateBucketOf(item.updated_at).label
        : group === "space"
          ? item.space
          : kindName(item.artifact_kind);
    groups.set(label, [...(groups.get(label) ?? []), item]);
  }
  const found = [...groups].map(([label, items]) => ({ label, artifacts: items }));
  return group === "date" ? found : found.sort((a, b) => a.label.localeCompare(b.label));
}

/** How many there are of each, by name. */
function counts(names: string[]): { value: string; label: string; count: number }[] {
  return [...new Set(names)]
    .sort()
    .map((name) => ({ value: name, label: name, count: names.filter((each) => each === name).length }));
}

export default function Artifacts() {
  const { artifacts, error } = useArtifacts();
  const { shared, error: sharedError } = useSharedArtifacts();
  const [kind, setKind] = useState("");
  const [sort, setSort] = useState<Sort>("newest");
  const [groupChoice, setGroupChoice] = useState<Group | null>(null);
  const [folded, setFolded] = useState<Set<string>>(new Set());
  // In the address, as on the Files page, so a link and the back button work.
  const [params, setParams] = useSearchParams();
  const [search, setSearch] = useState(params.get("q") ?? "");
  const space = params.get("space") ?? "";
  const folder = params.get("folder") ?? "";
  const { spaces: folderSpaces, failed: foldersFailed } = useFolders(true);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [doing, setDoing] = useState<"move" | "tag" | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const all = artifacts ?? [];
  const sharedAll = shared ?? [];
  const openedPath =
    folderSpaces.flatMap((item) => item.folders).find((entry) => entry.id === folder)?.path ?? "";
  // "Not in a folder" is not a place in one space, so it goes together with a space filter.
  const inOneFolder = folder !== "" && folder !== "unsorted";

  const spaces = counts(all.map((item) => item.space));
  const here = inFolder(all, space, folder, openedPath);
  const sharedHere = space || folder ? [] : sharedAll;
  const kinds = counts([
    ...here.map((item) => kindName(item.artifact_kind)),
    ...sharedHere.map((item) => kindName(item.kind)),
  ]);
  const shown = sorted(
    here.filter((item) => matchesWords(item, search) && (!kind || kindName(item.artifact_kind) === kind)),
    sort,
  );
  const sharedShown = sharedHere.filter(
    (item) => matchesWords(item, search) && (!kind || kindName(item.kind) === kind),
  );
  const canGroupBySpace = spaces.length > 1 && !space;
  const group: Group =
    groupChoice === null || (groupChoice === "space" && !canGroupBySpace)
      ? sort === "name"
        ? "none"
        : "date"
      : groupChoice;
  const groups = grouped(shown, group);
  const allFolded = groups.length > 1 && groups.every((item) => folded.has(item.label));
  const filtering = search.trim() !== "" || kind !== "" || (space !== "" && !inOneFolder);
  const hasAny = all.length > 0 || sharedAll.length > 0;
  const writable = new Set(folderSpaces.filter((item) => item.writable).map((item) => item.space));
  // Only what is on screen can be moved: a search must not hide a choice.
  const chosen = shown.filter((item) => selected.has(item.artifact));

  const nothingChosen = chosen.length === 0;
  useEffect(() => {
    if (nothingChosen) setDoing(null);
  }, [nothingChosen]);

  /** Show one folder, or everything, and drop the selection. */
  function choose(alias: string, id: string) {
    setParams({ ...(alias && { space: alias }), ...(id && { folder: id }) });
    clearSelection();
  }

  function clearSelection() {
    setSelected(new Set());
    setDoing(null);
  }

  function toggle(id: string) {
    setSelected((previous) => {
      const next = new Set(previous);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  }

  function toggleGroup(label: string) {
    setFolded((previous) => {
      const next = new Set(previous);
      if (!next.delete(label)) next.add(label);
      return next;
    });
  }

  /** Drop the search and the filters. An open folder stays open. */
  function clearFilters() {
    setSearch("");
    setKind("");
    if (space && !inOneFolder) choose("", folder);
  }

  /** Make a change to the folders; both lists then load again. */
  async function change(action: () => Promise<unknown>) {
    if (busy) return;
    setBusy(true);
    setProblem(null);
    try {
      await action();
      clearSelection();
      announceFoldersChanged();
    } catch (failure) {
      setProblem(failure instanceof Error ? failure.message : "Could not change folders.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={`files-page ${chosen.length > 0 ? "files-picking" : ""}`}>
      <FileFolders
        what="artifacts"
        spaces={folderSpaces}
        space={space}
        folder={folder}
        choose={choose}
        run={change}
        busy={busy}
        shown={artifacts && shown.length + sharedShown.length}
      />
      {error && <div className="notice">{error}</div>}
      {sharedError && <div className="notice">{sharedError}</div>}
      {!error && artifacts === null && <p className="muted">Loading…</p>}
      {artifacts && !hasAny && (
        <p className="muted">
          Nothing here yet. When an assistant makes a chart or a document for you, ask it to
          “keep this in Reef”.
        </p>
      )}

      {hasAny && (
        <>
          {foldersFailed && <div className="notice">Could not load folders.</div>}
          {problem && (
            <div role="alert" className="notice">
              {problem}
            </div>
          )}
          {chosen.length > 0 && !doing && (
            <div className="files-move">
              <span>
                {chosen.length} {chosen.length === 1 ? "artifact" : "artifacts"} selected
              </span>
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
              what="artifact"
              things={chosen.map((item) => `${item.space}/artifact/${item.artifact}`)}
              spaces={[...new Set(chosen.map((item) => item.space))]}
              onDone={() => {
                clearSelection();
                announceFoldersChanged();
              }}
              onCancel={() => setDoing(null)}
            />
          )}
          {chosen.length > 0 && doing === "move" && (
            <MoveTo
              what="artifact"
              count={chosen.length}
              spaces={folderSpaces.filter((item) => chosen.every((each) => each.space === item.space))}
              busy={busy}
              onMove={(id) =>
                void change(() =>
                  apiSend("POST", "/api/artifacts/move", {
                    artifacts: chosen.map((item) => item.artifact),
                    folder_id: id,
                  }),
                )
              }
              onCancel={() => setDoing(null)}
            />
          )}
          <ListToolbar
            what="artifacts"
            query={search}
            search={setSearch}
            type={
              kinds.length > 1 || kind
                ? {
                    value: kind,
                    choices: [
                      { value: "", label: "All types", count: here.length + sharedHere.length },
                      ...kinds,
                      // A chosen type stays in the list where there are none of it.
                      ...(kind && !kinds.some((item) => item.value === kind)
                        ? [{ value: kind, label: kind, count: 0 }]
                        : []),
                    ],
                    choose: setKind,
                  }
                : undefined
            }
            space={
              spaces.length > 1
                ? {
                    value: space,
                    choices: [{ value: "", label: "All spaces", count: all.length }, ...spaces],
                    choose: (name) => choose(name, inOneFolder ? "" : folder),
                  }
                : undefined
            }
            sort={{ value: sort, choices: SORTS, choose: (value) => setSort(value as Sort) }}
            group={{
              value: group,
              choices: [
                { value: "date", label: "Date" },
                ...(canGroupBySpace ? [{ value: "space", label: "Space" }] : []),
                { value: "kind", label: "Type" },
                { value: "none", label: "Nothing" },
              ],
              choose: (value) => {
                setGroupChoice(value as Group);
                setFolded(new Set());
              },
            }}
            folding={
              groups.length > 1
                ? {
                    folded: allFolded,
                    toggle: () => setFolded(new Set(allFolded ? [] : groups.map((item) => item.label))),
                  }
                : undefined
            }
            clear={filtering ? clearFilters : undefined}
          />
          {shown.length > 0 &&
            groups.map((item) => (
              <ListGroup
                key={item.label}
                label={item.label}
                folded={folded.has(item.label)}
                toggle={() => toggleGroup(item.label)}
              >
                <ArtifactRows
                  artifacts={item.artifacts}
                  showSpace={spaces.length > 1 && !space && group !== "space"}
                  folderMark={(each) => folderSeenFrom(each, folder, openedPath)}
                  pick={
                    writable.size > 0
                      ? { selected: new Set(chosen.map((each) => each.artifact)), may: (each) => writable.has(each.space) && !busy, toggle }
                      : undefined
                  }
                />
              </ListGroup>
            ))}
          {shown.length === 0 && sharedShown.length === 0 && (
            <p className="muted">
              {filtering ? "No artifact matches this." : "No artifacts in this folder."}
            </p>
          )}

          {sharedShown.length > 0 && (
            <section className="shared-with-you" aria-label="Shared with you">
              <h2>Shared with you</h2>
              <ul className="page-rows">
                {sharedShown.map((item) => (
                  <li key={item.share_id} className="page-row">
                    <Link
                      to={`/shared/${encodeURIComponent(item.share_id)}`}
                      className="page-row-link"
                    >
                      <span className="artifact-kind">{kindName(item.kind)}</span>
                      <span className="page-row-text">
                        <span className="page-row-title">{item.title}</span>
                        <span className="page-row-desc">{item.description}</span>
                      </span>
                      <span className="page-row-when">
                        {SHARE_LEVEL_LABELS[item.level]} · {relativeTime(item.created_at)}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </div>
  );
}
