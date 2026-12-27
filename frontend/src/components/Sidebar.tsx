/**
 * The desktop shell's persistent left pane: the places one can go to.
 *
 * It never lists what is in a place, and nothing in it opens: that grows without
 * end, and the page of a space shows it all.
 *
 * Active state comes from the address rather than local state. `Sidebar`
 * renders alongside `<Routes>` in `AppShell`, not inside one, so `useParams`
 * does not work here and `spaceOf` reads the address itself.
 */

import type { ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";

import { useIndex } from "../IndexProvider";

/** The space whose page, or a page of something in it, an address shows. */
function spaceOf(pathname: string): string | null {
  const match = /^\/s\/([^/]+)/.exec(pathname);
  try {
    return match && decodeURIComponent(match[1]!);
  } catch {
    return null;
  }
}

const HOME = <><path d="M3 10.5 12 3l9 7.5" /><path d="M5.5 9.5V20h13V9.5" /></>;
const GRAPH = (
  <>
    <circle cx="6" cy="7" r="2.5" />
    <circle cx="18" cy="6" r="2.5" />
    <circle cx="13" cy="18" r="2.5" />
    <path d="m8.5 6.8 7-.6M7.1 9.2l4.8 6.6M17.1 8.4l-3.2 7.2" />
  </>
);
const DREAMS = <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />;
const SPACES = <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z" />;
const ADD = <path d="M12 5v14M5 12h14" />;
const INVITE = (
  <>
    <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
    <circle cx="9" cy="7" r="4" />
    <path d="M19 8v6M22 11h-6" />
  </>
);

function Icon({ size, children }: { size: number; children: ReactNode }) {
  return (
    <svg className="side-index-icon" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      {children}
    </svg>
  );
}

/** Say who else sees a space. */
function peopleIn(space: { alias: string; people?: number }): string {
  if (space.alias === "personal") return "only you";
  return space.people === undefined ? "" : space.people === 1 ? "1 person" : `${space.people} people`;
}

export function Sidebar({
  collapsed = false,
  onExpand,
  onNavigate,
}: {
  /** When true, renders the compact 48px icon rail instead of the full list. */
  collapsed?: boolean;
  /** Called when the user clicks the Spaces icon in the collapsed rail to open the full sidebar/drawer. */
  onExpand?: () => void;
  /** Called when a navigation link is clicked (e.g., to close an overlay drawer). */
  onNavigate?: () => void;
}) {
  const { index } = useIndex();
  const { pathname } = useLocation();
  const here = spaceOf(pathname);

  if (collapsed) {
    const rail = (to: string, name: string, icon: ReactNode) => (
      <Link to={to} className={`side-rail-item ${pathname === to ? "active" : ""}`} aria-label={name} title={name}>
        <Icon size={15}>{icon}</Icon>
      </Link>
    );
    return (
      <nav className="side side-rail" aria-label="Workspace navigation">
        <div className="side-rail-group">
          {rail("/", "Home", HOME)}
          {rail("/graph", "Graph", GRAPH)}
          {rail("/dreams", "Dream journal", DREAMS)}
          <div className="side-rail-sep" aria-hidden="true" />
          <button
            type="button"
            className={`side-rail-item ${here ? "active" : ""}`}
            aria-label="Spaces"
            title="Spaces"
            onClick={onExpand}
          >
            <Icon size={15}>{SPACES}</Icon>
          </button>
          {rail("/spaces/new", "New space", ADD)}
        </div>
        <div className="side-rail-bottom">{rail("/invite", "Invite someone to reef", INVITE)}</div>
      </nav>
    );
  }

  const page = (to: string, name: string, icon: ReactNode) => (
    <Link
      to={to}
      className={`side-item ${pathname === to ? "active" : ""}`}
      aria-current={pathname === to ? "page" : undefined}
      onClick={onNavigate}
    >
      <Icon size={14}>{icon}</Icon>
      <span>{name}</span>
    </Link>
  );

  return (
    <nav className="side" aria-label="Workspace navigation">
      <div className="side-scroll">
        {page("/", "Home", HOME)}
        {page("/graph", "Graph", GRAPH)}
        {page("/dreams", "Dream journal", DREAMS)}
        <div className="side-label">Spaces</div>
        {index?.spaces.map((space) => (
          <Link
            key={space.alias}
            to={`/s/${encodeURIComponent(space.alias)}`}
            className={`side-item ${space.alias === here ? "active" : ""}`}
            aria-current={space.alias === here ? "page" : undefined}
            onClick={onNavigate}
          >
            <span className="side-space-name">{space.alias}</span>
            <span className="side-people">{peopleIn(space)}</span>
          </Link>
        ))}
        <Link to="/spaces/new" className="side-newspace" onClick={onNavigate}>
          + New space
        </Link>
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
