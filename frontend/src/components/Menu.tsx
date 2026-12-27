/**
 * A button that opens a small menu, used by the list pages.
 *
 * It follows the ARIA menu-button pattern: the arrow keys, Home, End and the
 * first letter move through the items; Escape and Tab close the menu.
 */

import { createContext, useContext, useEffect, useId, useRef, useState } from "react";
import type { KeyboardEvent, ReactNode } from "react";

/** Closes the menu an item is in and returns the focus to its button. */
const CloseMenu = createContext<() => void>(() => {});

export function Menu({ name, label, align = "left", className = "", children }: {
  /** What a screen reader says; it contains the text on the button. */
  name: string;
  label: ReactNode;
  align?: "left" | "right";
  className?: string;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement | null>(null);
  const wrapper = useRef<HTMLDivElement | null>(null);
  const menu = useRef<HTMLDivElement | null>(null);
  const id = useId();

  const items = () =>
    [...(menu.current?.querySelectorAll<HTMLElement>("[role^=menuitem]") ?? [])];

  useEffect(() => {
    if (!open) return;
    (items().find((item) => item.getAttribute("aria-checked") === "true") ?? items()[0])?.focus();
    function onPointerDown(event: PointerEvent) {
      if (!wrapper.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [open]);

  function close() {
    setOpen(false);
    button.current?.focus();
  }

  function onMenuKey(event: KeyboardEvent) {
    // The page has arrow keys and Escape of its own, for the preview.
    event.stopPropagation();
    if (event.key === "Tab") return close();
    const all = items();
    const at = all.indexOf(document.activeElement as HTMLElement);
    let next: HTMLElement | undefined;
    if (event.key === "Escape") close();
    else if (event.key === "ArrowDown") next = all[(at + 1) % all.length];
    else if (event.key === "ArrowUp") next = all[(at - 1 + all.length) % all.length];
    else if (event.key === "Home") next = all[0];
    else if (event.key === "End") next = all.at(-1);
    else if (event.key.length === 1 && event.key !== " " && !event.ctrlKey && !event.metaKey) {
      next = [...all.slice(at + 1), ...all.slice(0, at + 1)].find((item) =>
        item.textContent?.toLowerCase().startsWith(event.key.toLowerCase()),
      );
    } else return;
    event.preventDefault();
    next?.focus();
  }

  return (
    <div className={`menu ${className}`} ref={wrapper}>
      <button
        ref={button}
        type="button"
        className="menu-button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        aria-label={name}
        onClick={() => setOpen((was) => !was)}
        onKeyDown={(event) => {
          if (event.key !== "ArrowDown") return;
          event.preventDefault();
          event.stopPropagation();
          setOpen(true);
        }}
      >
        {label}
      </button>
      {open && (
        <div
          id={id}
          ref={menu}
          role="menu"
          aria-label={name}
          className={`menu-list menu-list-${align}`}
          onKeyDown={onMenuKey}
        >
          <CloseMenu.Provider value={close}>{children}</CloseMenu.Provider>
        </div>
      )}
    </div>
  );
}

/** The arrow that says a button opens a menu. */
export function MenuCaret() {
  return (
    <svg className="menu-caret" width="10" height="10" viewBox="0 0 12 12" aria-hidden="true">
      <path d="M3 4.5 6 7.5 9 4.5" />
    </svg>
  );
}

/** One thing to do, or with `checked`, one of several to choose from. */
export function MenuItem({ label, checked, danger = false, onSelect }: {
  label: string;
  checked?: boolean;
  danger?: boolean;
  onSelect: () => void;
}) {
  const close = useContext(CloseMenu);
  return (
    <button
      type="button"
      role={checked === undefined ? "menuitem" : "menuitemradio"}
      aria-checked={checked}
      aria-label={label}
      tabIndex={-1}
      className={`menu-item ${danger ? "menu-item-danger" : ""}`}
      onClick={() => {
        close();
        onSelect();
      }}
    >
      <span className="menu-item-label">{label}</span>
    </button>
  );
}
