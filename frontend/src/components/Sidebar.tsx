/**
 * The desktop shell's persistent left pane: the pages that cover everything,
 * and below them every space with its engrams, artifacts and files.
 *
 * A space comes first and the kind of thing second, since a space decides who
 * sees what is in it, and a folder belongs to one space. Artifacts and files
 * only show in a space that has them, or when you are on their page.
 *
 * Active state comes from the address rather than local state. `Sidebar`
 * renders alongside `<Routes>` in `AppShell`, not inside one, so `useParams`
 * does not work here and `placeOf` reads the address itself. The space
 * and the kind you are in are open, unless you folded them yourself.
 *
 * Only the space you are in shows its members: every row would be a fetch of
 * its own.
 */

import { ResourceLink } from "./ResourceLink";
import { useCallback, useRef, useState, type DragEvent, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";

import { getSpaceFolds, isFoldOpen, setSpaceFold } from "../spaceFolds";
import { folderHref, useFolders } from "../useFolders";
import { useIndex } from "../IndexProvider";
import { useMembers } from "../useMembers";
import { useMembersSheet } from "../useMembersSheet";
import { FoldArrow } from "./FoldArrow";
import { SidebarFolders } from "./SidebarFolders";
import { AvatarStack } from "./Avatar";

type Kind = "engrams" | "artifacts" | "files";

/** The pages that show one kind, of all spaces or of the one in `?space=`. */
const KIND_PAGES: Record<string, Kind> = { "/index": "engrams", "/artifacts": "artifacts", "/files": "files" };

interface Place {
  space: string | null;
  kind: Kind | null;
  /** The path of the engram that is open. */
  engram: string | null;
}

/** Read from an address which space, kind and engram it shows. */
function placeOf(pathname: string, search: string): Place {
  const page = KIND_PAGES[pathname];
  if (page) return { space: new URLSearchParams(search).get("space"), kind: page, engram: null };
  const match = /^\/s\/([^/]+)(?:\/(engram|e|artifact|new)(?:\/(.*))?)?$/.exec(pathname);
  if (!match) return { space: null, kind: null, engram: null };
  try {
    const isEngram = match[2] === "engram" || match[2] === "e";
    return {
      space: decodeURIComponent(match[1]!),
      kind: match[2] === "artifact" ? "artifacts" : "engrams",
      engram: isEngram ? decodeURIComponent(match[3] ?? "") : null,
    };
  } catch {
    return { space: null, kind: null, engram: null };
  }
}

/** How long something is held over a closed row before the row opens. */
const LINGER_MS = 500;

/** A row that heard nothing for this long was left. Firefox speaks every 350 ms. */
const LEFT_MS = 450;

/**
 * Where the reader's own choice to fold the list of spaces is kept. The older
 * `spacesOpen` is not read: folding that list did not hide the folders.
 */
const SPACES_FOLD_KEY = "reef.sidebar.spacesShown";

/** Read such a choice; null when the reader never made one. */
function readFold(key: string): boolean | null {
  try {
    const stored = window.localStorage.getItem(key);
    return stored === "true" ? true : stored === "false" ? false : null;
  } catch {
    return null;
  }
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
  const place = placeOf(location.pathname, location.search);
  const { spaces: folderSpaces } = useFolders(!collapsed);

  const { members } = useMembers(collapsed ? null : place.space);
  const { openMembers } = useMembersSheet();
  const [folds, setFolds] = useState(getSpaceFolds);

  const [spacesOpen, setSpacesOpen] = useState(() => readFold(SPACES_FOLD_KEY) ?? true);
  const foldSpaces = useCallback((open: boolean) => {
    window.localStorage.setItem(SPACES_FOLD_KEY, String(open));
    setSpacesOpen(open);
  }, []);

  const toggleFold = useCallback((alias: string, open: boolean) => {
    setFolds((previous) => setSpaceFold(previous, alias, open));
  }, []);

  // A folder in a closed space is no place to drop on, so a row opens when
  // something that belongs in there is held over it.
  const held = useRef({ key: "", since: 0, last: 0 });
  function openWhenHeld(event: DragEvent, key: string, kinds: Kind[]) {
    if (!kinds.some((what) => event.dataTransfer.types.includes(`application/reef-${what}`))) return;
    const now = Date.now();
    const { since, last } = held.current;
    const stayed = held.current.key === key && now - last < LEFT_MS;
    held.current = { key, since: stayed ? since : now, last: now };
    if (stayed && now - since > LINGER_MS) toggleFold(key, true);
  }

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
            className={`side-rail-item ${location.pathname === "/index" && !place.space ? "active" : ""}`}
            aria-label="Engrams"
            title="Engrams"
          >
            <svg className="side-index-icon" width="15" height="15" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M4 6h16M4 12h16M4 18h10" />
            </svg>
          </Link>

          <Link
            to="/artifacts"
            className={`side-rail-item ${location.pathname === "/artifacts" && !place.space ? "active" : ""}`}
            aria-label="Artifacts"
            title="Artifacts"
          >
            <svg className="side-index-icon" width="15" height="15" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M4 4v16h16M9 16v-5M14 16V7M19 16v-3" />
            </svg>
          </Link>

          <Link
            to="/files"
            className={`side-rail-item ${location.pathname === "/files" && !place.space ? "active" : ""}`}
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
            className={`side-rail-item ${place.space ? "active" : ""}`}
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

  const total = (of: (item: (typeof folderSpaces)[number]) => number) =>
    folderSpaces.length > 0 ? folderSpaces.reduce((sum, item) => sum + of(item), 0) : null;

  /** One page that covers every space. */
  const page = (to: string, name: string, icon: ReactNode, count: number | null = null) => (
    <Link
      to={to}
      className={`side-item ${location.pathname === to && !place.space ? "active" : ""}`}
      onClick={onNavigate}
    >
      <svg className="side-index-icon" width="14" height="14" viewBox="0 0 24 24" aria-hidden="true">
        {icon}
      </svg>
      <span>{name}</span>
      {count !== null && <span className="side-count">{count}</span>}
    </Link>
  );

  return (
    <nav className="side" aria-label="Workspace navigation">
      <div className="side-scroll">
        <div className="side-label">Everything</div>
        {page("/", "Home", <><path d="M3 10.5 12 3l9 7.5" /><path d="M5.5 9.5V20h13V9.5" /></>)}
        {page(
          "/index",
          "Engrams",
          <path d="M4 6h16M4 12h16M4 18h10" />,
          index && index.spaces.reduce((sum, space) => sum + space.engrams.length, 0),
        )}
        {page("/artifacts", "Artifacts", <path d="M4 4v16h16M9 16v-5M14 16V7M19 16v-3" />, total((item) => item.total_artifacts))}
        {page(
          "/files",
          "Files",
          <>
            <rect x="3" y="2.5" width="9" height="19" rx="1" />
            <path d="M7.5 2.5v19" />
            <rect x="12" y="4" width="4.5" height="18" rx="1" transform="rotate(-16 12 4)" />
          </>,
          total((item) => item.total_files),
        )}
        {page("/dreams", "Dream journal", <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />)}

        <div className="side-label side-label-section">
          Spaces
          <FoldArrow name="Spaces" open={spacesOpen} toggle={() => foldSpaces(!spacesOpen)} />
        </div>

        {spacesOpen && index?.spaces.map((space) => {
          const alias = space.alias;
          const isHere = alias === place.space;
          const isOpen = isFoldOpen(folds, alias, isHere);
          const holds = folderSpaces.find((item) => item.space === alias);
          const onSpacePage = location.pathname === `/s/${encodeURIComponent(alias)}`;

          /** One kind of thing in this space: its row, and what is in it when open. */
          const kind = (what: Kind, name: string, to: string, count: number, inside: ReactNode) => {
            const key = `${alias}/${what}`;
            const isViewed = isHere && place.kind === what && !onSpacePage;
            const kindOpen = inside !== null && isFoldOpen(folds, key, isHere && place.kind === what);
            // Something listed below this row carries the mark instead of it.
            const folder = new URLSearchParams(location.search).get("folder");
            const showsPart = what === "engrams"
              ? space.engrams.some((engram) => engram.path === place.engram)
              : folder === "unsorted" || holds?.folders.some((entry) => entry.id === folder);
            return (
              <>
                <div
                  className={`side-row ${isViewed && !(kindOpen && showsPart) ? "active" : ""}`}
                  onDragOver={inside !== null && !kindOpen ? (event) => openWhenHeld(event, key, [what]) : undefined}
                >
                  {inside !== null ? (
                    <FoldArrow name={`${name} in ${alias}`} open={kindOpen} toggle={() => toggleFold(key, !kindOpen)} />
                  ) : (
                    <span className="side-twist side-twist-blank" aria-hidden="true" />
                  )}
                  <Link to={to} className="side-item side-kind" onClick={onNavigate}>
                    <span>{name}</span>
                    <span className="side-count">{count}</span>
                  </Link>
                </div>
                {kindOpen && <div className="side-inside">{inside}</div>}
              </>
            );
          };

          return (
            <div key={alias}>
              <div
                className={`side-row ${isHere && (onSpacePage || !isOpen) ? "active" : ""}`}
                onDragOver={isOpen ? undefined : (event) => openWhenHeld(event, alias, ["artifacts", "files"])}
              >
                <FoldArrow name={alias} open={isOpen} toggle={() => toggleFold(alias, !isOpen)} />
                <Link to={`/s/${encodeURIComponent(alias)}`} className="side-item" onClick={onNavigate}>
                  <span className="side-space-name">{alias}</span>
                  {isHere && alias !== "personal" && members && (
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
                          openMembers(alias);
                        }}
                        ariaLabel={`Members of ${alias}`}
                      />
                    </span>
                  )}
                </Link>
              </div>

              {isOpen && (
                <div className="side-inside" role="group" aria-label={`In ${alias}`}>
                  {kind(
                    "engrams",
                    "Engrams",
                    `/index?${new URLSearchParams({ space: alias })}`,
                    space.engrams.length,
                    <>
                      {space.engrams.map((engram) => (
                        <ResourceLink
                          key={engram.path}
                          space={alias} path={engram.path}
                          className={`side-page ${isHere && place.engram === engram.path ? "active" : ""}`}
                          onClick={onNavigate}
                        >
                          {engram.title || engram.path}
                        </ResourceLink>
                      ))}
                      <Link to={`/s/${encodeURIComponent(alias)}/new`} className="side-newpage" onClick={onNavigate}>
                        + New engram
                      </Link>
                    </>,
                  )}
                  {holds && (holds.total_artifacts > 0 || (isHere && place.kind === "artifacts")) && kind(
                    "artifacts",
                    "Artifacts",
                    folderHref("artifacts", alias, ""),
                    holds.total_artifacts,
                    holds.folders.length > 0 ? <SidebarFolders what="artifacts" item={holds} onNavigate={onNavigate} /> : null,
                  )}
                  {holds && (holds.total_files > 0 || (isHere && place.kind === "files")) && kind(
                    "files",
                    "Files",
                    folderHref("files", alias, ""),
                    holds.total_files,
                    holds.folders.length > 0 ? <SidebarFolders what="files" item={holds} onNavigate={onNavigate} /> : null,
                  )}
                </div>
              )}
            </div>
          );
        })}

        {spacesOpen && (
          <Link to="/spaces/new" className="side-newspace" onClick={onNavigate}>
            + New space
          </Link>
        )}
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
