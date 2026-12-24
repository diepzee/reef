/** Every artifact from every space, with a search and a filter by space. */

import { useState } from "react";

import { ArtifactRows } from "../components/ArtifactRows";
import { useArtifacts } from "../useArtifacts";

export default function Artifacts() {
  const { artifacts, error } = useArtifacts();
  const [search, setSearch] = useState("");
  const [space, setSpace] = useState("");

  const all = artifacts ?? [];
  const spaces = [...new Set(all.map((artifact) => artifact.space))].sort();
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = all.filter((artifact) => {
    const text = `${artifact.title} ${artifact.description}`.toLowerCase();
    return (!space || artifact.space === space) && words.every((word) => text.includes(word));
  });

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
      {!error && artifacts === null && <p className="muted">Loading…</p>}
      {artifacts && all.length === 0 && (
        <p className="muted">
          Nothing here yet. When an assistant makes a chart or a document for you, ask it to
          “keep this in Reef”.
        </p>
      )}

      {all.length > 0 && (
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
          {shown.length > 0 ? (
            <ArtifactRows artifacts={shown} showSpace />
          ) : (
            <p className="muted">No artifact matches this.</p>
          )}
        </>
      )}
    </div>
  );
}
