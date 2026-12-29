/**
 * The account row at the foot of the sidebar, and the menu behind it.
 *
 * Everything that is about *the person* rather than about a space lives here:
 * their profile, taking their data out, and signing out. Export used to sit
 * in the nav between Index and the space list, which read as a third way to
 * browse; it is an account action, so it belongs behind the name.
 *
 * The trigger is the avatar and name together — a bigger target than either
 * alone, and the whole row is what reads as "you" in the pane.
 *
 * Rendered once, in the top right corner of the top bar, where it opens
 * downwards. The name shows next to the picture on wide screens only.
 */

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Link } from "react-router-dom";

import { apiSend } from "../api";
import { currentTheme, setTheme, subscribeTheme, type ThemeChoice } from "../theme";
import type { Me } from "../types";
import { useReleaseNotes } from "../useReleaseNotes";
import { Avatar } from "./Avatar";

const THEMES: Array<{ value: ThemeChoice; label: string }> = [
  { value: "system", label: "System" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
];

export function AccountMenu({
  me,
  placement = "up",
  onNavigate,
}: {
  me: Me | null;
  /** Which way the popup opens: "up" in the full sidebar, "rail" beside the icon rail, "down" in a header. */
  placement?: "up" | "down" | "rail";
  /** Optional callback after picking a navigation item (e.g., to close a drawer). */
  onNavigate?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const wrapper = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const { unread, openReleaseNotes } = useReleaseNotes();
  const theme = useSyncExternalStore(subscribeTheme, currentTheme);

  // One listener pair for the whole menu, attached only while it is open, so
  // a closed menu costs nothing. `pointerdown` rather than `click`: closing
  // on the way down matches every native menu, and it fires before a link
  // inside the menu would navigate.
  useEffect(() => {
    if (!open) return;

    function onPointerDown(event: PointerEvent) {
      if (!wrapper.current?.contains(event.target as Node)) setOpen(false);
    }

    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      setOpen(false);
      // Escape should leave focus where the reader can carry on from, which
      // is the control they opened the menu with.
      trigger.current?.focus();
    }

    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  async function handleSignOut() {
    setSigningOut(true);
    try {
      // The backend hands back a WorkOS logout URL when it knows the
      // upstream AuthKit session id; navigating there ends that session
      // too. Without it, only reef's cookie is gone and the next login
      // redirect would silently sign the user right back in.
      const result = await apiSend<{ ok: boolean; logout_url?: string }>(
        "POST",
        "/api/auth/logout",
      );
      window.location.href = result.logout_url ?? "/app/signed-out";
    } catch {
      setSigningOut(false);
      setOpen(false);
    }
  }

  function handlePick() {
    setOpen(false);
    onNavigate?.();
  }

  const isRail = placement === "rail";
  const label = me?.display_name ?? "Account";

  return (
    <div className={`acct acct-${placement}`} ref={wrapper}>
      <button
        type="button"
        ref={trigger}
        className={`acct-trigger ${isRail ? "acct-trigger-rail" : ""}`}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={placement === "up" ? undefined : label}
        title={isRail ? label : undefined}
        onClick={() => setOpen((wasOpen) => !wasOpen)}
      >
        {me ? (
          <Avatar name={me.display_name} size="sm" src={me.avatar} />
        ) : isRail ? (
          <span className="acct-rail-placeholder" aria-hidden="true" />
        ) : null}
        {!isRail && <span className="side-me-name">{me?.display_name ?? ""}</span>}
        {/* Visible with the menu closed — a dot only the menu's contents
            carry tells nobody anything until they've already opened it. */}
        {unread && <span className="acct-dot" aria-label="unread" />}
        {!isRail && (
          <svg
            className={`acct-caret ${open ? "open" : ""}`}
            width="10"
            height="10"
            viewBox="0 0 12 12"
            aria-hidden="true"
          >
            <path d="M3 4.5 6 7.5 9 4.5" />
          </svg>
        )}
      </button>

      {open && (
        <div className="acct-menu" role="menu">
          <Link to="/settings" role="menuitem" className="acct-item" onClick={handlePick}>Settings</Link>
          <Link to="/dreams" role="menuitem" className="acct-item" onClick={handlePick}>Dream journal</Link>
          <Link
            to="/profile"
            role="menuitem"
            className="acct-item"
            onClick={handlePick}
          >
            Profile
          </Link>
          <Link
            to="/memory"
            role="menuitem"
            className="acct-item"
            onClick={handlePick}
          >
            Memory
          </Link>
          <Link
            to="/connect"
            role="menuitem"
            className="acct-item"
            onClick={handlePick}
          >
            Connect
          </Link>
          <Link
            to="/export"
            role="menuitem"
            className="acct-item"
            onClick={handlePick}
          >
            Export
          </Link>
          <button
            type="button"
            role="menuitem"
            className="acct-item"
            onClick={() => {
              handlePick();
              openReleaseNotes();
            }}
          >
            What's new
            {unread && <span className="acct-dot" aria-label="unread" />}
          </button>
          <div className="acct-sep" role="separator" />
          {/* Picking a theme leaves the menu open, unlike every other item:
              the result shows behind it, and the next pick is one click. */}
          <div role="group" aria-labelledby={`acct-theme-${placement}`}>
            <div className="side-label" id={`acct-theme-${placement}`}>
              Theme
            </div>
            {THEMES.map(({ value, label }) => (
              <button
                key={value}
                type="button"
                role="menuitemradio"
                aria-checked={theme === value}
                className="acct-item"
                onClick={() => setTheme(value)}
              >
                {label}
                {theme === value && (
                  <svg
                    className="acct-check"
                    width="12"
                    height="12"
                    viewBox="0 0 12 12"
                    aria-hidden="true"
                  >
                    <path d="M2.5 6.5 5 9l4.5-5.5" />
                  </svg>
                )}
              </button>
            ))}
          </div>
          <div className="acct-sep" role="separator" />
          <button
            type="button"
            role="menuitem"
            className="acct-item"
            disabled={signingOut}
            onClick={handleSignOut}
          >
            Sign out
          </button>
        </div>
      )}
    </div>
  );
}
