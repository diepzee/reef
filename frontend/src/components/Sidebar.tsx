/**
 * The desktop shell's persistent left pane: brand, every space the
 * principal can see, the active space's engrams nested under it, "new engram"
 * / "new space" actions, and an account row with sign-out.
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

import { useCallback, useState } from "react";
import { Link, useLocation } from "react-router-dom";

import { getSpaceFolds, isSpaceOpen, setSpaceFold } from "../spaceFolds";
import { useIndex } from "../IndexProvider";
import { useMembers } from "../useMembers";
import { useMembersSheet } from "../useMembersSheet";
import type { Me } from "../types";
import { AccountMenu } from "./AccountMenu";
import { AvatarStack } from "./Avatar";

/** Parse the active space alias and (if on an engram route) active engram path from a pathname. */
function parseLocation(pathname: string): { space: string | null; engram: string | null } {
  const decoded = decodeURIComponent(pathname);
  const spaceMatch = decoded.match(/^\/s\/([^/]+)/);
  const engramMatch = decoded.match(/^\/s\/[^/]+\/engram\/(.*)$/);
  return {
    space: spaceMatch?.[1] ?? null,
    engram: engramMatch?.[1] ?? null,
  };
}


export function Sidebar({ me }: { me: Me | null }) {
  const { index } = useIndex();
  const location = useLocation();
  const { space: activeSpace, engram: activeEngram } = parseLocation(location.pathname);

  const { members } = useMembers(activeSpace);
  const { openMembers } = useMembersSheet();
  const [folds, setFolds] = useState(getSpaceFolds);

  const toggleFold = useCallback((alias: string, open: boolean) => {
    setFolds((previous) => setSpaceFold(previous, alias, open));
  }, []);

  return (
    <nav className="side" aria-label="Workspace navigation">
      <div className="side-label">Workspace</div>

      <Link
        to="/"
        className={`side-item ${location.pathname === "/" ? "active" : ""}`}
      >
        <svg className="side-index-icon" width="14" height="14" viewBox="0 0 24 24" aria-hidden="true">
          <circle cx="6" cy="6" r="2.5" />
          <circle cx="18" cy="7" r="2.5" />
          <circle cx="12" cy="18" r="2.5" />
          <path d="M8.2 6.4 15.5 6.8M7.3 8.1l3.6 7.8M16.9 9.2 13.2 15.9" />
        </svg>
        <span>Graph</span>
      </Link>

      <Link
        to="/index"
        className={`side-item ${location.pathname === "/index" ? "active" : ""}`}
      >
        <svg className="side-index-icon" width="14" height="14" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M4 6h16M4 12h16M4 18h10" />
        </svg>
        <span>Index</span>
      </Link>

      <Link
        to="/dreams"
        className={`side-item ${location.pathname === "/dreams" ? "active" : ""}`}
      >
        <svg className="side-index-icon" width="14" height="14" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />
        </svg>
        <span>Dream journal</span>
      </Link>

      <div className="side-label">Spaces</div>

      {index?.spaces.map((space) => {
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
              <Link to={`/s/${space.alias}`} className="side-item">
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
                        onClick={() => openMembers(space.alias)}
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
                  <Link
                    key={engram.path}
                    to={`/s/${space.alias}/engram/${engram.path}`}
                    className={`side-page ${activeEngram === engram.path ? "active" : ""}`}
                  >
                    {engram.title || engram.path}
                  </Link>
                ))}
                <Link to={`/s/${space.alias}/new`} className="side-newpage">
                  + New engram
                </Link>
              </>
            )}
          </div>
        );
      })}

      <Link to="/spaces/new" className="side-newspace">
        + New space
      </Link>

      <div className="side-foot">
        <Link to="/invite" className="side-foot-link">
          Invite someone to <span className="reef-name">reef</span>
        </Link>
      </div>

      <AccountMenu me={me} />
    </nav>
  );
}
