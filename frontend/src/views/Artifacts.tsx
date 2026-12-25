/** Every artifact from every space, plus those shared with you. */

import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { apiSend } from "../api";
import { kindName } from "../artifactSvg";
import { ArtifactRows } from "../components/ArtifactRows";
import { SHARE_LEVEL_LABELS } from "../components/ArtifactShares";
import { MoveTo } from "../components/MoveTo";
import { relativeTime } from "../relativeTime";
import { inFolder, matchesWords, useArtifacts } from "../useArtifacts";
import { announceFoldersChanged, useFolders } from "../useFolders";
import { useSharedArtifacts } from "../useSharedArtifacts";
import { FileFolders } from "./FileFolders";
import { folderSeenFrom } from "./Files";

export default function Artifacts() {
  const { artifacts, error } = useArtifacts();
  const { shared, error: sharedError } = useSharedArtifacts();
  const [search, setSearch] = useState("");
  // In the address, as on the Files page, so a link and the back button work.
  const [params, setParams] = useSearchParams();
  const space = params.get("space") ?? "";
  const folder = params.get("folder") ?? "";
  const { spaces: folderSpaces, failed: foldersFailed } = useFolders(true);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [moving, setMoving] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const all = artifacts ?? [];
  const sharedAll = shared ?? [];
  const spaces = [...new Set(all.map((artifact) => artifact.space))].sort();
  const openedPath =
    folderSpaces.flatMap((item) => item.folders).find((entry) => entry.id === folder)?.path ?? "";
  const shown = inFolder(all, space, folder, openedPath).filter((item) => matchesWords(item, search));
  const sharedShown = sharedAll.filter((item) => matchesWords(item, search));
  const hasAny = all.length > 0 || sharedAll.length > 0;
  const writable = new Set(folderSpaces.filter((item) => item.writable).map((item) => item.space));
  // Only what is on screen can be moved: a search must not hide a choice.
  const chosen = shown.filter((item) => selected.has(item.artifact));

  /** Show one folder, or everything, and drop the selection. */
  function choose(alias: string, id: string) {
    setParams({ ...(alias && { space: alias }), ...(id && { folder: id }) });
    clearSelection();
  }

  function clearSelection() {
    setSelected(new Set());
    setMoving(false);
  }

  function toggle(id: string) {
    setSelected((previous) => {
      const next = new Set(previous);
      if (!next.delete(id)) next.add(id);
      return next;
    });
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
    <div>
      <div className="files-head">
        <div>
          <h1>Artifacts</h1>
          <p className="muted">Charts, diagrams, pages and documents your assistants made for you.</p>
        </div>
        {artifacts && (
          <span className="files-summary">
            {all.length} {all.length === 1 ? "artifact" : "artifacts"}
          </span>
        )}
      </div>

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
          <FileFolders
            what="artifacts"
            spaces={folderSpaces}
            space={space}
            folder={folder}
            choose={choose}
            run={change}
            busy={busy}
          />
          {foldersFailed && <div className="notice">Could not load folders.</div>}
          {problem && (
            <div role="alert" className="notice">
              {problem}
            </div>
          )}
          {chosen.length > 0 && !moving && (
            <div className="files-move">
              <span>
                {chosen.length} {chosen.length === 1 ? "artifact" : "artifacts"} selected
              </span>
              <button type="button" className="primary" disabled={busy} onClick={() => setMoving(true)}>
                Move to…
              </button>
              <button type="button" onClick={clearSelection}>
                Clear
              </button>
            </div>
          )}
          {chosen.length > 0 && moving && (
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
              onCancel={() => setMoving(false)}
            />
          )}
          <div className="files-toolbar">
            <input
              type="search"
              aria-label="Search artifacts"
              placeholder="Search by title or description"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
            {spaces.length > 1 && (
              <div className="files-chips" role="group" aria-label="Filter by space">
                {["", ...spaces].map((name) => (
                  <button
                    key={name}
                    type="button"
                    className={`files-chip ${space === name ? "files-chip-active" : ""}`}
                    aria-pressed={space === name}
                    onClick={() => choose(name, "")}
                  >
                    {name || "All spaces"}
                    <span className="files-chip-count">
                      {name ? all.filter((artifact) => artifact.space === name).length : all.length}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>
          {all.length > 0 &&
            (shown.length > 0 ? (
              <ArtifactRows
                artifacts={shown}
                showSpace
                folderMark={(item) => folderSeenFrom(item, folder, openedPath)}
                pick={
                  writable.size > 0
                    ? { selected, may: (item) => writable.has(item.space) && !busy, toggle }
                    : undefined
                }
              />
            ) : (
              (folder || sharedShown.length === 0) && (
                <p className="muted">
                  {folder && !search.trim() ? "No artifacts in this folder." : "No artifact matches this."}
                </p>
              )
            ))}

          {sharedAll.length > 0 && !space && !folder && (
            <section className="shared-with-you" aria-label="Shared with you">
              <h2>Shared with you</h2>
              {sharedShown.length > 0 ? (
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
              ) : (
                <p className="muted">No shared artifact matches this.</p>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}
