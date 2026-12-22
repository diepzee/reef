/**
 * The landing view: every space the signed-in person can see.
 * Defaults to the G3 Memory Graph view (`Graph | List | Grid`), while keeping
 * list and tile views one click away and persisted in localStorage.
 */

import { apiGet } from "../api";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { AvatarStack } from "../components/Avatar";
import { SpaceGraph } from "../components/SpaceGraph";
import { useIndex } from "../IndexProvider";
import { useMembers } from "../useMembers";
import { getSpacesView, setSpacesView, type SpacesView } from "../spacesView";
import type { SpaceIndex } from "../types";

/** One space row in List view: alias, counts, and (for shared spaces) its member stack. */
function SpaceCard({ space }: { space: SpaceIndex }) {
  const isPersonal = space.alias === "personal";
  const { members } = useMembers(space.alias);
  const engramCount = space.engrams.length;

  return (
    <Link to={`/s/${encodeURIComponent(space.alias)}`} className="card space-card">
      <span className="space-card-row">
        <span className="space-card-text">
          <span className="space-card-alias">{space.alias}</span>
          <span className="space-card-sub muted">
            {engramCount} engram{engramCount === 1 ? "" : "s"}
            {isPersonal ? " · only you" : ""}
          </span>
        </span>
        {!isPersonal && members && (
          <AvatarStack
            people={members.members.map((member) => ({
              name: member.display_name,
              src: member.avatar,
            }))}
            size="sm"
            ariaLabel={`Members of ${space.alias}`}
          />
        )}
      </span>
    </Link>
  );
}

/** One space tile in Grid view: clean bordered Precision Grid card. */
function SpaceTile({ space }: { space: SpaceIndex }) {
  const isPersonal = space.alias === "personal";
  const { members } = useMembers(space.alias);
  const engramCount = space.engrams.length;

  return (
    <Link to={`/s/${encodeURIComponent(space.alias)}`} className="space-tile">
      <span className="space-card-alias">{isPersonal ? "Personal" : space.alias}</span>
      <span className="space-card-sub muted">
        {engramCount} engram{engramCount === 1 ? "" : "s"}
        {isPersonal ? " · only you" : ""}
      </span>
      {!isPersonal && members && (
        <AvatarStack
          people={members.members.map((member) => ({
            name: member.display_name,
            src: member.avatar,
          }))}
          size="sm"
          ariaLabel={`Members of ${space.alias}`}
        />
      )}
    </Link>
  );
}

export default function Home() {
  const { index, error } = useIndex();
  const [setup, setSetup] = useState(false);
  useEffect(() => {
    let active = true;
    apiGet<{ feedback?: string }>("/api/connect").then(
      result => { if (active) setSetup(Boolean(result?.feedback)); },
      () => {}, // The permanent Connect link still works when tracking is off.
    );
    return () => { active = false; };
  }, []);
  const spaces = index?.spaces ?? null;
  const [view, setView] = useState<SpacesView>(getSpacesView);

  const totalEngrams =
    spaces?.reduce((sum, entry) => sum + entry.engrams.length, 0) ?? 0;

  function pick(next: SpacesView) {
    setView(next);
    setSpacesView(next);
  }

  return (
    <div>
      <div className="spaces-head">
        <h1>Spaces</h1>
        {spaces && (
          <span className="spaces-meta">
            {spaces.length} {spaces.length === 1 ? "space" : "spaces"} ·{" "}
            {totalEngrams} {totalEngrams === 1 ? "engram" : "engrams"}
          </span>
        )}
        <Link to="/connect" className="index-shortcut">Connect</Link>
        <Link to="/index" className="index-shortcut">
          Index
        </Link>
        <Link to="/export" className="index-shortcut">
          Export
        </Link>
        <div className="segview" role="tablist" aria-label="View">
          <button
            type="button"
            role="tab"
            className={`seg ${view === "graph" ? "seg-active" : ""}`}
            aria-selected={view === "graph"}
            aria-label="Graph view"
            onClick={() => pick("graph")}
          >
            Graph
          </button>
          <button
            type="button"
            role="tab"
            className={`seg ${view === "list" ? "seg-active" : ""}`}
            aria-selected={view === "list"}
            aria-label="List view"
            onClick={() => pick("list")}
          >
            List
          </button>
          <button
            type="button"
            role="tab"
            className={`seg ${view === "grid" ? "seg-active" : ""}`}
            aria-selected={view === "grid"}
            aria-label="Grid view"
            onClick={() => pick("grid")}
          >
            Grid
          </button>
        </div>
        <Link to="/spaces/new" className="button">
          New space
        </Link>
      </div>

      {setup && <Link className="card setup-invite" to="/connect">
        <strong>Get your first answer from Reef →</strong>
        <span className="muted">Save a fact, connect an assistant and check what it remembers.</span>
      </Link>}
      {error && <div className="notice">{error}</div>}
      {!error && spaces === null && <p className="muted">Loading…</p>}
      {spaces !== null && spaces.length === 0 && (
        <p className="muted">No spaces yet.</p>
      )}

      {view === "graph" && spaces && spaces.length > 0 && <SpaceGraph spaces={spaces} />}

      {view === "list" && (
        <ul className="card-list">
          {spaces?.map((space) => (
            <li key={space.alias}>
              <SpaceCard space={space} />
            </li>
          ))}
        </ul>
      )}

      {view === "grid" && (
        <ul className="tile-grid">
          {spaces?.map((space) => (
            <li key={space.alias}>
              <SpaceTile space={space} />
            </li>
          ))}
          <li>
            <Link to="/spaces/new" className="space-tile space-tile-new">
              <span className="space-tile-plus" aria-hidden="true">
                +
              </span>
              New space
            </Link>
          </li>
        </ul>
      )}
    </div>
  );
}
