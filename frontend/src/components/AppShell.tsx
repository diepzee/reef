/**
 * The app's top-level chrome: a two-pane desktop shell at `≥900px`
 * (persistent `Sidebar` + scrollable content pane), or today's stacked
 * mobile header above the routed content below that width.
 *
 * Fetches the signed-in person once on mount and shows them in the top
 * right corner, at every width, through `AccountMenu`.
 *
 * Also owns the single shared `MembersSheet` instance: the space header
 * (`SpaceView`'s whobar), the sidebar's active-space avatar stack, and
 * (from Task 6) the page header all need to open "the" members sheet for
 * whatever space they're showing, and there must only ever be one sheet
 * mounted at a time. `MembersSheetContext` (its own module — see
 * `useMembersSheet.ts` — so `Sidebar.tsx` can import the hook without an
 * `AppShell` <-> `Sidebar` circular import) hands every descendant an
 * `openMembers(space)` callback; the sheet itself renders here, keyed by
 * the space it's showing so switching spaces resets its local state (the
 * v1 stale-disclosure lesson — see `MembersSheet`'s docstring). Closing
 * only flips `sheetOpen`, leaving `sheetSpace` in place, so the sheet's
 * content stays put while it animates away instead of vanishing.
 *
 * The mobile header's brand row also carries the identity pass's serif
 * tagline, but only while Home (`/`) is the routed view — every other
 * mobile screen keeps the plain brand row, matching the spec's "Home gets
 * the serif tagline ... under the brand row".
 */

import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { Link, useLocation } from "react-router-dom";

import { ApiError, apiGet, apiSend } from "../api";
import type { Me, ReleaseNotesFeed } from "../types";
import { MeContext } from "../useMe";
import { useMediaQuery } from "../useMediaQuery";
import { MembersSheetContext } from "../useMembersSheet";
import { ReleaseNotesContext } from "../useReleaseNotes";
import { AccountMenu } from "./AccountMenu";
import { MembersSheet } from "./MembersSheet";
import { FrondGlyph } from "./ReefMark";
import { ReleaseNotes } from "./ReleaseNotes";
import { Sidebar } from "./Sidebar";

const SIDEBAR_STORAGE_KEY = "reef.sidebarCollapsed";

function readDesktopCollapsed(): boolean {
  try {
    return window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}

export function AppShell({ children }: { children: ReactNode }) {
  const isDesktop = useMediaQuery("(min-width: 900px)");
  const isMedium = useMediaQuery("(min-width: 640px)");
  const location = useLocation();
  const [me, setMe] = useState<Me | null>(null);
  const [desktopCollapsed, setDesktopCollapsed] = useState<boolean>(readDesktopCollapsed);
  const [drawerOpen, setDrawerOpen] = useState(false);

  const toggleDesktopCollapsed = useCallback((next?: boolean) => {
    setDesktopCollapsed((prev) => {
      const value = typeof next === "boolean" ? next : !prev;
      try {
        window.localStorage.setItem(SIDEBAR_STORAGE_KEY, value ? "1" : "0");
      } catch {
        // Storage unavailable (private browsing / sandbox).
      }
      return value;
    });
  }, []);

  // Close the overlay drawer whenever the user navigates or widens to desktop.
  useEffect(() => {
    setDrawerOpen(false);
  }, [location.pathname, isDesktop]);

  // Escape dismisses the overlay drawer.
  useEffect(() => {
    if (!drawerOpen) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setDrawerOpen(false);
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [drawerOpen]);

  const [sheetSpace, setSheetSpace] = useState<string | null>(null);
  const [sheetOpen, setSheetOpen] = useState(false);

  const openMembers = useCallback((space: string) => {
    setSheetSpace(space);
    setSheetOpen(true);
  }, []);
  const closeMembers = useCallback(() => setSheetOpen(false), []);
  const sheetContextValue = useMemo(() => ({ openMembers }), [openMembers]);

  const [feed, setFeed] = useState<ReleaseNotesFeed | null>(null);
  const [releaseNotesOpen, setReleaseNotesOpen] = useState(false);

  const openReleaseNotes = useCallback(() => {
    setReleaseNotesOpen(true);
    // Opening *is* reading, so the mark moves now rather than on close: a
    // reader who navigates away mid-panel has still seen it, and coming
    // back to the same dot would read as the app having lost the fact.
    apiSend("POST", "/api/release-notes/seen")
      .then(() => {
        setFeed((current) => (current ? { ...current, unread: false } : current));
      })
      .catch(() => {
        // The dot staying lit is the whole cost of a failed stamp, and the
        // next open tries again. Not worth an error surface.
      });
  }, []);

  const releaseNotesContextValue = useMemo(
    () => ({ unread: feed?.unread ?? false, openReleaseNotes }),
    [feed?.unread, openReleaseNotes],
  );

  const setAvatar = useCallback((avatar: string | null) => {
    setMe((current) => (current ? { ...current, avatar } : current));
  }, []);
  const meContextValue = useMemo(() => ({ me, setAvatar }), [me, setAvatar]);

  useEffect(() => {
    let cancelled = false;
    apiGet<ReleaseNotesFeed>("/api/release-notes")
      .then((payload) => {
        if (!cancelled) setFeed(payload);
      })
      .catch(() => {
        // The panel is not load-bearing: a failure here costs the reader a
        // list of changes, and must not cost them the app.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    apiGet<Me>("/api/me")
      .then((payload) => {
        if (!cancelled) setMe(payload);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        // A 401 is already being handled by apiGet's redirect to the login
        // route; any other failure just leaves the account row blank —
        // there's no dedicated error surface for the shell chrome itself.
        if (err instanceof ApiError && err.status === 401) return;
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const sheet = sheetSpace !== null && (
    <MembersSheet
      key={sheetSpace}
      space={sheetSpace}
      open={sheetOpen}
      onClose={closeMembers}
    />
  );

  const breadcrumb = useMemo<Array<{ label: string; to?: string; mono?: boolean }>>(() => {
    let p = location.pathname;
    try {
      p = decodeURIComponent(location.pathname);
    } catch {
      // Malformed percent-encoding in hand-typed URLs falls back to raw pathname.
    }
    if (p === "/") return [{ label: "Home" }];
    if (p === "/index") return [{ label: "Engrams" }];
    if (p === "/artifacts") return [{ label: "Artifacts" }];
    if (p.startsWith("/shared/")) {
      return [
        { label: "Artifacts", to: "/artifacts" },
        { label: "Shared artifact" },
      ];
    }
    if (p === "/files") return [{ label: "Files" }];
    if (p === "/tags") return [{ label: "Tag" }];
    if (p === "/dreams") return [{ label: "Dream journal" }];
    if (p === "/memory") return [{ label: "Memory settings" }];
    if (p === "/profile") return [{ label: "Profile" }];
    if (p === "/export") return [{ label: "Export" }];
    if (p === "/invite") return [{ label: "Invite" }];
    if (p.startsWith("/invited/")) return [{ label: "Invitation" }];
    if (p === "/connect") return [{ label: "Connect" }];
    if (p === "/spaces/new") return [{ label: "New space" }];
    const engramMatch = p.match(/^\/s\/([^/]+)\/(?:engram|e)\/(.+)$/);
    if (engramMatch) {
      return [
        { label: engramMatch[1]!, to: `/s/${encodeURIComponent(engramMatch[1]!)}` },
        { label: engramMatch[2]!, mono: true },
      ];
    }
    const artifactMatch = p.match(/^\/s\/([^/]+)\/artifact\/[^/]+$/);
    if (artifactMatch) {
      return [
        { label: artifactMatch[1]!, to: `/s/${encodeURIComponent(artifactMatch[1]!)}` },
        { label: "Artifact" },
      ];
    }
    const newMatch = p.match(/^\/s\/([^/]+)\/new$/);
    if (newMatch) {
      return [
        { label: newMatch[1]!, to: `/s/${encodeURIComponent(newMatch[1]!)}` },
        { label: "New engram" },
      ];
    }
    const spaceMatch = p.match(/^\/s\/([^/]+)$/);
    if (spaceMatch) return [{ label: spaceMatch[1]! }];
    return [];
  }, [location.pathname]);

  const isWideView = location.pathname === "/";
  const sidebarExpanded = isDesktop ? !desktopCollapsed : drawerOpen;
  const showRail = (isDesktop && desktopCollapsed) || (!isDesktop && isMedium);

  function handleToggleSidebar() {
    if (isDesktop) {
      toggleDesktopCollapsed();
    } else {
      setDrawerOpen((wasOpen) => !wasOpen);
    }
  }

  const shellBodyClass = isDesktop
    ? desktopCollapsed
      ? "shell-body shell-body-rail"
      : "shell-body"
    : isMedium
      ? "shell-body shell-body-rail"
      : "shell-body shell-body-phone";

  return (
    <MeContext.Provider value={meContextValue}>
      <MembersSheetContext.Provider value={sheetContextValue}>
          <ReleaseNotesContext.Provider value={releaseNotesContextValue}>
            <div className="shell">
              <header className="topbar">
                <div className="topbar-left">
                  <button
                    type="button"
                    className={`topbar-toggle ${sidebarExpanded ? "active" : ""}`}
                    aria-label={sidebarExpanded ? "Collapse sidebar" : "Expand sidebar"}
                    aria-expanded={sidebarExpanded}
                    title={sidebarExpanded ? "Collapse sidebar" : "Expand sidebar"}
                    onClick={handleToggleSidebar}
                  >
                    <svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" aria-hidden="true">
                      <rect x="1.75" y="2.25" width="12.5" height="11.5" rx="1.5" />
                      <line x1="5.75" y1="2.25" x2="5.75" y2="13.75" />
                    </svg>
                  </button>
                  <Link to="/" className="topbar-brand">
                    <FrondGlyph color="currentColor" accent="var(--accent)" size={18} />
                    <span>reef</span>
                  </Link>
                  {breadcrumb.map((part, i) => (
                    <span key={i} className="topbar-crumb-wrap">
                      <span className="topbar-slash" aria-hidden="true">/</span>
                      {part.to ? (
                        <Link to={part.to} className="topbar-crumb">
                          {part.label}
                        </Link>
                      ) : (
                        <span className={`topbar-crumb ${part.mono ? "topbar-crumb-mono" : ""}`}>
                          {part.label}
                        </span>
                      )}
                    </span>
                  ))}
                </div>
                <AccountMenu me={me} placement="down" />
              </header>

              <div className={shellBodyClass}>
                {isDesktop ? (
                  <Sidebar
                    collapsed={desktopCollapsed}
                    onExpand={() => toggleDesktopCollapsed(false)}
                  />
                ) : showRail ? (
                  <Sidebar
                    collapsed
                    onExpand={() => setDrawerOpen(true)}
                  />
                ) : null}

                <div className="content">
                  <div className={`app-stack ${isWideView ? "app-stack-wide" : ""}`}>
                    {children}
                  </div>
                </div>
              </div>

              {!isDesktop && drawerOpen && (
                <>
                  <div
                    className="side-drawer-backdrop"
                    aria-hidden="true"
                    onClick={() => setDrawerOpen(false)}
                  />
                  <div className="side-drawer" role="dialog" aria-label="Workspace navigation">
                    <Sidebar onNavigate={() => setDrawerOpen(false)} />
                  </div>
                </>
              )}
            </div>
            {sheet}
            {releaseNotesOpen && (
              <ReleaseNotes
                entries={feed?.entries ?? []}
                onClose={() => setReleaseNotesOpen(false)}
              />
            )}
          </ReleaseNotesContext.Provider>
        </MembersSheetContext.Provider>
    </MeContext.Provider>
  );
}
