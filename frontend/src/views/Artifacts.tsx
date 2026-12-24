/** Every artifact from every space, plus those shared with you. */

import { useState } from "react";
import { Link } from "react-router-dom";

import { kindName } from "../artifactSvg";
import { ArtifactRows } from "../components/ArtifactRows";
import { SHARE_LEVEL_LABELS } from "../components/ArtifactShares";
import { relativeTime } from "../relativeTime";
import { useArtifacts } from "../useArtifacts";
import { useSharedArtifacts } from "../useSharedArtifacts";

export default function Artifacts() {
  const { artifacts, error } = useArtifacts();
  const { shared, error: sharedError } = useSharedArtifacts();
  const [search, setSearch] = useState("");
  const [space, setSpace] = useState("");

  const all = artifacts ?? [];
  const sharedAll = shared ?? [];
  const spaces = [...new Set(all.map((artifact) => artifact.space))].sort();
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = all.filter((artifact) => {
    const text = `${artifact.title} ${artifact.description}`.toLowerCase();
    return (!space || artifact.space === space) && words.every((word) => text.includes(word));
  });
  const sharedShown = sharedAll.filter((artifact) => {
    const text = `${artifact.title} ${artifact.description}`.toLowerCase();
    return !space && words.every((word) => text.includes(word));
  });
  const hasAny = all.length > 0 || sharedAll.length > 0;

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
                    onClick={() => setSpace(name)}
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
              <ArtifactRows artifacts={shown} showSpace />
            ) : (
              sharedShown.length === 0 && <p className="muted">No artifact matches this.</p>
            ))}

          {sharedAll.length > 0 && !space && (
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
