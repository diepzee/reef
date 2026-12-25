/**
 * The account menu: what it opens, and that it announces itself properly.
 *
 * The menu is a popup, so the trigger has to report whether it is open —
 * without `aria-expanded` a screen-reader user gets no signal that anything
 * happened. Sign-out is the one irreversible-ish item and lives behind a
 * separator from the navigation items.
 */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import type { Me } from "../types";
import { ReleaseNotesContext } from "../useReleaseNotes";
import { wholeApi } from "../testApi";

let sent: Array<{ method: string; path: string }> = [];

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: class extends Error {},
  apiGet: () => Promise.resolve({}),
  apiSend: (method: string, path: string) => {
    sent.push({ method, path });
    return Promise.resolve({});
  },
  apiDownload: () => Promise.resolve(),
}));

const { AccountMenu } = await import("./AccountMenu");

const ME: Me = {
  person_id: "p1",
  email: "reader@example.com",
  display_name: "Wouter",
  avatar: null,
  view_origin: null,
};

function renderMenu(me: Me | null = ME) {
  render(
    <MemoryRouter>
      <ReleaseNotesContext.Provider
        value={{ unread: false, openReleaseNotes: () => {} }}
      >
        <AccountMenu me={me} />
      </ReleaseNotesContext.Provider>
    </MemoryRouter>,
  );
}

/** The trigger button. */
function trigger(): HTMLButtonElement {
  return screen.getByRole("button", { name: /Wouter/ }) as HTMLButtonElement;
}

beforeEach(() => {
  sent = [];
  window.localStorage.clear();
  document.documentElement.removeAttribute("data-theme");
});

afterEach(cleanup);

test("it starts closed, and says so", () => {
  renderMenu();
  expect(trigger().getAttribute("aria-expanded")).toBe("false");
  expect(screen.queryByRole("menu")).toBeNull();
});

test("opening reveals the menu and updates the announcement", () => {
  renderMenu();
  fireEvent.click(trigger());
  expect(trigger().getAttribute("aria-expanded")).toBe("true");
  expect(screen.getByRole("menu")).toBeDefined();
});

test("the menu holds profile, connect, export, and sign-out", () => {
  renderMenu();
  fireEvent.click(trigger());
  expect(screen.getByText("Profile").getAttribute("href")).toBe("/profile");
  expect(screen.getByText("Memory").getAttribute("href")).toBe("/memory");
  expect(screen.getByText("Connect").getAttribute("href")).toBe("/connect");
  expect(screen.getByText("Export").getAttribute("href")).toBe("/export");
  expect(screen.getByText("Sign out")).toBeDefined();
  // Sign out is separated from the navigation items rather than sitting
  // among them, where it would be easy to hit by accident.
  expect(document.querySelector('[role="separator"]')).not.toBeNull();
});

test("clicking the trigger again closes it", () => {
  renderMenu();
  fireEvent.click(trigger());
  fireEvent.click(trigger());
  expect(screen.queryByRole("menu")).toBeNull();
});

test("signing out posts to the sign-out route", () => {
  renderMenu();
  fireEvent.click(trigger());
  fireEvent.click(screen.getByText("Sign out"));
  expect(sent.length).toBe(1);
  expect(sent[0]!.path).toContain("logout");
});

test("a person who has not loaded yet does not break the menu", () => {
  // AppShell renders this before /api/me resolves.
  renderMenu(null);
  expect(screen.getByRole("button")).toBeDefined();
});

test("the what's new item opens the panel and is marked when unread", () => {
  let opened = false;
  render(
    <MemoryRouter>
      <ReleaseNotesContext.Provider
        value={{ unread: true, openReleaseNotes: () => (opened = true) }}
      >
        <AccountMenu me={ME} />
      </ReleaseNotesContext.Provider>
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByRole("button", { name: /Wouter/ }));
  fireEvent.click(screen.getByRole("menuitem", { name: /what's new/i }));
  expect(opened).toBe(true);
  expect(screen.getByLabelText("unread")).toBeDefined();
});

/** The theme option with this name. */
function themeOption(name: string): HTMLElement {
  return screen.getByRole("menuitemradio", { name });
}

test("the menu offers three themes and marks System when nothing is stored", () => {
  renderMenu();
  fireEvent.click(trigger());
  const group = screen.getByRole("group", { name: "Theme" });
  expect(group.querySelectorAll('[role="menuitemradio"]').length).toBe(3);
  expect(themeOption("System").getAttribute("aria-checked")).toBe("true");
  expect(themeOption("Light").getAttribute("aria-checked")).toBe("false");
  expect(themeOption("Dark").getAttribute("aria-checked")).toBe("false");
});

test("the theme in force is the one marked", () => {
  document.documentElement.setAttribute("data-theme", "dark");
  renderMenu();
  fireEvent.click(trigger());
  expect(themeOption("Dark").getAttribute("aria-checked")).toBe("true");
  expect(themeOption("System").getAttribute("aria-checked")).toBe("false");
});

test("picking a theme applies it, stores it, and leaves the menu open", () => {
  renderMenu();
  fireEvent.click(trigger());
  fireEvent.click(themeOption("Dark"));
  expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
  expect(window.localStorage.getItem("reef-theme")).toBe("dark");
  expect(themeOption("Dark").getAttribute("aria-checked")).toBe("true");
  // Still open, so the next pick needs no reopening.
  fireEvent.click(themeOption("System"));
  expect(document.documentElement.hasAttribute("data-theme")).toBe(false);
  expect(window.localStorage.getItem("reef-theme")).toBeNull();
  expect(themeOption("System").getAttribute("aria-checked")).toBe("true");
});

test("the theme options are real buttons, and Escape still closes from one", () => {
  // The menu has no arrow-key handling: its items are reached with Tab, so
  // each option has to be focusable by itself.
  renderMenu();
  fireEvent.click(trigger());
  const light = themeOption("Light");
  expect(light.tagName).toBe("BUTTON");
  light.focus();
  expect(document.activeElement).toBe(light);
  fireEvent.keyDown(light, { key: "Escape" });
  expect(screen.queryByRole("menu")).toBeNull();
  expect(document.activeElement).toBe(trigger());
});
