/**
 * The desktop shell's persistent left pane: brand, every space the
 * principal can see, the active space's engrams nested under it, "new engram"
 * / "new space" actions.
 *
 * Active state comes from the route rather than local state — `useParams`
 * only works inside a matched `<Route>`, and `Sidebar` renders alongside
 * `<Routes>` in `AppShell`, not inside one — so this parses the current
 * location's `/s/<alias>` (and `/s/<alias>/engram/<path>`) prefixes instead.
 *
 * Per the brief's documented narrowing: showing every space row's member
 * stack would be an N+1 fetch (one `useMembers` call per space). Only the
 * *active* space's stack is fetched and shown; every other space row (and
 * the personal space, which has no membership to administer) shows its
 * engram count instead.
 *
 * Each space row wears that space's own organism in its own hue, the same
 * mark `Home`'s cards and `EngramView`'s page bar carry — so a space is
 * recognized by its creature everywhere it appears, not just on the landing
 * screen. It replaced a plain tinted dot, which carried the hue but threw
 * away the half of a space's identity that is actually distinctive.
 */

import { ResourceLink } from "./ResourceLink";
import { useCallback, useState } from "react";
import { Link, useLocation } from "react-router-dom";

import { getSpaceFolds, isSpaceOpen, setSpaceFold } from "../spaceFolds";
import { useIndex } from "../IndexProvider";
import { useMembers } from "../useMembers";
import { useMembersSheet } from "../useMembersSheet";
import { SidebarFolders } from "./SidebarFolders";
import { AvatarStack } from "./Avatar";

/** Parse the active space alias and (if on an engram route) active engram path from a pathname. */
function parseLocation(pathname: string): { space: string | null; engram: string | null } {
  const match = /^\/s\/([^/]+)(?:\/(?:engram|e)\/(.*))?/.exec(pathname);
  try {
    return {
      space: match ? decodeURIComponent(match[1]!) : null,
      engram: match?.[2] === undefined ? null : decodeURIComponent(match[2]),
    };
  } catch {
    return { space: null, engram: null };
  }
}

/** Where the reader's own choice to fold a section open or shut is kept. */
const FILES_FOLD_KEY = "reef.sidebar.filesOpen";
const ARTIFACTS_FOLD_KEY = "reef.sidebar.artifactsOpen";
const SPACES_FOLD_KEY = "reef.sidebar.spacesOpen";

/** Read such a choice; null when the reader never made one. */
function readFold(key: string): boolean | null {
  try {
    const stored = window.localStorage.getItem(key);
    return stored === "true" ? true : stored === "false" ? false : null;
  } catch {
    return null;
  }
}

/** The arrow on a section's heading. */
function SectionTwist({ name, open, toggle }: { name: string; open: boolean; toggle: () => void }) {
  return (
    <button
      type="button"
      className="side-twist"
      aria-expanded={open}
      aria-label={`${open ? "Collapse" : "Expand"} ${name}`}
      onClick={toggle}
    >
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
        <path d="M4.5 2.5 8 6l-3.5 3.5" />
      </svg>
    </button>
  );
}

export function Sidebar({
  collapsed = false,
  onExpand,
  onNavigate,
}: {
  /** When true, renders the compact 48px icon rail instead of the full tree. */
  collapsed?: boolean;
  /** Called when the user clicks the Spaces icon in the collapsed rail to open the full sidebar/drawer. */
  onExpand?: () => void;
  /** Called when a navigation link is clicked (e.g., to close an overlay drawer). */
  onNavigate?: () => void;
}) {
  const { index } = useIndex();
  const location = useLocation();
  const { space: activeSpace, engram: activeEngram } = parseLocation(location.pathname);

  const { members } = useMembers(collapsed ? null : activeSpace);
  const { openMembers } = useMembersSheet();
  const [folds, setFolds] = useState(getSpaceFolds);

  // Like a space: open while you are on it, unless you folded it yourself.
  const [filesFold, setFilesFold] = useState(() => readFold(FILES_FOLD_KEY));
  const filesOpen = filesFold ?? location.pathname === "/files";
  const foldFiles = useCallback((open: boolean) => {
    window.localStorage.setItem(FILES_FOLD_KEY, String(open));
    setFilesFold(open);
  }, []);

  const [artifactsFold, setArtifactsFold] = useState(() => readFold(ARTIFACTS_FOLD_KEY));
  const artifactsOpen = artifactsFold ?? location.pathname === "/artifacts";
  const foldArtifacts = useCallback((open: boolean) => {
    window.localStorage.setItem(ARTIFACTS_FOLD_KEY, String(open));
    setArtifactsFold(open);
  }, []);

  const [spacesOpen, setSpacesOpen] = useState(() => readFold(SPACES_FOLD_KEY) ?? true);
  const foldSpaces = useCallback((open: boolean) => {
    window.localStorage.setItem(SPACES_FOLD_KEY, String(open));
    setSpacesOpen(open);
  }, []);

  const toggleFold = useCallback((alias: string, open: boolean) => {
    setFolds((previous) => setSpaceFold(previous, alias, open));
  }, []);

  if (collapsed) {
    return (
      <nav className="side side-rail" aria-label="Workspace navigation">
        <div className="side-rail-group">
          <Link
            to="/"
            className={`side-rail-item ${location.pathname === "/" ? "active" : ""}`}
            aria-label="Home"
            title="Home"
          >
            <svg className="side-index-icon" width="15" height="15" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M3 10.5 12 3l9 7.5" />
              <path d="M5.5 9.5V20h13V9.5" />
            </svg>
          </Link>

          <Link
            to="/index"
            className={`side-rail-item ${location.pathname === "/index" ? "active" : ""}`}
            aria-label="Index"
            title="Index"
          >
            <svg className="side-index-icon" width="15" height="15" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M4 6h16M4 12h16M4 18h10" />
            </svg>
          </Link>

          <Link
            to="/artifacts"
            className={`side-rail-item ${location.pathname === "/artifacts" ? "active" : ""}`}
            aria-label="Artifacts"
            title="Artifacts"
          >
            <svg className="side-index-icon" width="15" height="15" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M4 4v16h16M9 16v-5M14 16V7M19 16v-3" />
            </svg>
          </Link>

          <Link
            to="/files"
            className={`side-rail-item ${location.pathname === "/files" ? "active" : ""}`}
            aria-label="Files"
            title="Files"
          >
            <svg className="side-index-icon" width="15" height="15" viewBox="0 0 24 24" aria-hidden="true">
              <rect x="3" y="2.5" width="9" height="19" rx="1" />
              <path d="M7.5 2.5v19" />
              <rect x="12" y="4" width="4.5" height="18" rx="1" transform="rotate(-16 12 4)" />
            </svg>
          </Link>

          <Link
            to="/dreams"
            className={`side-rail-item ${location.pathname === "/dreams" ? "active" : ""}`}
            aria-label="Dream journal"
            title="Dream journal"
          >
            <svg className="side-index-icon" width="15" height="15" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />
            </svg>
          </Link>

          <div className="side-rail-sep" aria-hidden="true" />

          <button
            type="button"
            className={`side-rail-item ${activeSpace ? "active" : ""}`}
            aria-label="Spaces"
            title="Spaces"
            onClick={() => {
              foldSpaces(true);
              onExpand?.();
            }}
          >
            <svg className="side-index-icon" width="15" height="15" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z" />
            </svg>
          </button>

          <Link
            to="/spaces/new"
            className={`side-rail-item ${location.pathname === "/spaces/new" ? "active" : ""}`}
            aria-label="New space"
            title="New space"
          >
            <svg className="side-index-icon" width="15" height="15" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M12 5v14M5 12h14" />
            </svg>
          </Link>
        </div>

        <div className="side-rail-bottom">
          <Link
            to="/invite"
            className={`side-rail-item ${location.pathname === "/invite" ? "active" : ""}`}
            aria-label="Invite someone to reef"
            title="Invite someone to reef"
          >
            <svg className="side-index-icon" width="15" height="15" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
              <circle cx="9" cy="7" r="4" />
              <path d="M19 8v6M22 11h-6" />
            </svg>
          </Link>
        </div>
      </nav>
    );
  }

  return (
    <nav className="side" aria-label="Workspace navigation">
      <div className="side-scroll">
        <div className="side-label">Workspace</div>

        <Link
          to="/"
          className={`side-item ${location.pathname === "/" ? "active" : ""}`}
          onClick={onNavigate}
        >
          <svg className="side-index-icon" width="14" height="14" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M3 10.5 12 3l9 7.5" />
            <path d="M5.5 9.5V20h13V9.5" />
          </svg>
          <span>Home</span>
        </Link>

        <Link
          to="/index"
          className={`side-item ${location.pathname === "/index" ? "active" : ""}`}
          onClick={onNavigate}
        >
          <svg className="side-index-icon" width="14" height="14" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M4 6h16M4 12h16M4 18h10" />
          </svg>
          <span>Index</span>
        </Link>

        <Link
          to="/dreams"
          className={`side-item ${location.pathname === "/dreams" ? "active" : ""}`}
          onClick={onNavigate}
        >
          <svg className="side-index-icon" width="14" height="14" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />
          </svg>
          <span>Dream journal</span>
        </Link>

        <div className="side-label side-label-section">
          Spaces
          <SectionTwist name="Spaces" open={spacesOpen} toggle={() => foldSpaces(!spacesOpen)} />
        </div>

        {spacesOpen && index?.spaces.map((space) => {
          const isActive = space.alias === activeSpace;
          const isPersonal = space.alias === "personal";
          const hasEngrams = space.engrams.length > 0;
          const isOpen = isSpaceOpen(folds, space.alias, isActive, hasEngrams);

          return (
            <div key={space.alias}>
              <div className={`side-row ${isActive ? "active" : ""}`}>
                {hasEngrams ? (
                  <button
                    type="button"
                    className="side-twist"
                    aria-expanded={isOpen}
                    aria-label={`${isOpen ? "Collapse" : "Expand"} ${space.alias}`}
                    onClick={() => toggleFold(space.alias, !isOpen)}
                  >
                    <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
                      <path d="M4.5 2.5 8 6l-3.5 3.5" />
                    </svg>
                  </button>
                ) : (
                  <span className="side-twist side-twist-blank" aria-hidden="true" />
                )}
                <Link to={`/s/${encodeURIComponent(space.alias)}`} className="side-item" onClick={onNavigate}>
                  <span className="side-space-name">{space.alias}</span>
                  {isActive && !isPersonal ? (
                    members && (
                      <span
                        className="side-item-right"
                        onClick={(event) => {
                          event.preventDefault();
                          event.stopPropagation();
                        }}
                      >
                        <AvatarStack
                          people={members.members.map((member) => ({
                            name: member.display_name,
                            src: member.avatar,
                          }))}
                          size="sm"
                          onClick={() => {
                            onNavigate?.();
                            openMembers(space.alias);
                          }}
                          ariaLabel={`Members of ${space.alias}`}
                        />
                      </span>
                    )
                  ) : (
                    <span className="side-count">{space.engrams.length}</span>
                  )}
                </Link>
              </div>

              {isOpen && (
                <>
                  {space.engrams.map((engram) => (
                    <ResourceLink
                      key={engram.path}
                      space={space.alias} path={engram.path}
                      className={`side-page ${activeEngram === engram.path ? "active" : ""}`}
                      onClick={onNavigate}
                    >
                      {engram.title || engram.path}
                    </ResourceLink>
                  ))}
                  <Link to={`/s/${encodeURIComponent(space.alias)}/new`} className="side-newpage" onClick={onNavigate}>
                    + New engram
                  </Link>
                </>
              )}
            </div>
          );
        })}

        {spacesOpen && (
          <Link to="/spaces/new" className="side-newspace" onClick={onNavigate}>
            + New space
          </Link>
        )}

        {/* The heading is the way to all of them; its arrow folds the folders. */}
        <div className="side-label side-label-section">
          <Link
            to="/artifacts"
            className={location.pathname === "/artifacts" && !location.search ? "active" : ""}
            onClick={onNavigate}
          >
            Artifacts
          </Link>
          <SectionTwist name="Artifacts" open={artifactsOpen} toggle={() => foldArtifacts(!artifactsOpen)} />
        </div>
        {artifactsOpen && <SidebarFolders what="artifacts" onNavigate={onNavigate} />}

        <div className="side-label side-label-section">
          <Link
            to="/files"
            className={location.pathname === "/files" && !location.search ? "active" : ""}
            onClick={onNavigate}
          >
            Files
          </Link>
          <SectionTwist name="Files" open={filesOpen} toggle={() => foldFiles(!filesOpen)} />
        </div>
        {filesOpen && <SidebarFolders what="files" onNavigate={onNavigate} />}
      </div>

      <div className="side-bottom">
        <div className="side-foot">
          <Link to="/invite" className="side-foot-link" onClick={onNavigate}>
            Invite someone to <span className="reef-name">reef</span>
          </Link>
        </div>
      </div>
    </nav>
  );
}
