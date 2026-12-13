/**
 * The theme choice: what is stored, what lands on `<html>`, and that a
 * browser without usable storage still gets a working choice.
 */

import { afterEach, beforeEach, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { THEME_KEY, currentTheme, setTheme, storedTheme, subscribeTheme } from "./theme";

const root = document.documentElement;
const realStorage = Object.getOwnPropertyDescriptor(window, "localStorage");

/** Make every read of `window.localStorage` throw, as a locked-down browser does. */
function breakStorage() {
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    get() {
      throw new Error("storage is off");
    },
  });
}

function restoreStorage() {
  if (realStorage) Object.defineProperty(window, "localStorage", realStorage);
  else delete (window as unknown as { localStorage?: Storage }).localStorage;
}

beforeEach(() => {
  window.localStorage.clear();
  root.removeAttribute("data-theme");
});

afterEach(restoreStorage);

test("light and dark are set on <html> and stored", () => {
  setTheme("dark");
  expect(root.getAttribute("data-theme")).toBe("dark");
  expect(window.localStorage.getItem(THEME_KEY)).toBe("dark");
  expect(currentTheme()).toBe("dark");

  setTheme("light");
  expect(root.getAttribute("data-theme")).toBe("light");
  expect(window.localStorage.getItem(THEME_KEY)).toBe("light");
});

test("system clears both the attribute and the key", () => {
  setTheme("dark");
  setTheme("system");
  expect(root.hasAttribute("data-theme")).toBe(false);
  expect(window.localStorage.getItem(THEME_KEY)).toBeNull();
  expect(currentTheme()).toBe("system");
  expect(storedTheme()).toBe("system");
});

test("a stored value that is not a theme is ignored", () => {
  window.localStorage.setItem(THEME_KEY, "sepia");
  expect(storedTheme()).toBe("system");
  root.setAttribute("data-theme", "sepia");
  expect(currentTheme()).toBe("system");
});

test("without storage the choice still applies, and nothing throws", () => {
  breakStorage();
  expect(storedTheme()).toBe("system");
  expect(() => setTheme("dark")).not.toThrow();
  expect(root.getAttribute("data-theme")).toBe("dark");
  expect(currentTheme()).toBe("dark");
  expect(() => setTheme("system")).not.toThrow();
  expect(root.hasAttribute("data-theme")).toBe(false);
});

test("a choice made in another tab is taken over", () => {
  let notified = 0;
  const unsubscribe = subscribeTheme(() => notified++);

  // What the browser does in this tab when another one writes the key.
  window.localStorage.setItem(THEME_KEY, "dark");
  window.dispatchEvent(new window.StorageEvent("storage", { key: THEME_KEY }));
  expect(root.getAttribute("data-theme")).toBe("dark");
  expect(notified).toBe(1);

  window.dispatchEvent(new window.StorageEvent("storage", { key: "reef.other" }));
  expect(notified).toBe(1);

  unsubscribe();
  window.localStorage.removeItem(THEME_KEY);
  window.dispatchEvent(new window.StorageEvent("storage", { key: THEME_KEY }));
  expect(root.getAttribute("data-theme")).toBe("dark");
});

test("the script in index.html reads the same key", () => {
  // That script cannot import this module: it has to run before anything
  // else loads. This is what keeps the two from drifting apart.
  const html = readFileSync(join(import.meta.dir, "..", "index.html"), "utf8");
  expect(html).toContain(`localStorage.getItem("${THEME_KEY}")`);
  expect(html.indexOf(THEME_KEY)).toBeLessThan(html.indexOf("</head>"));
});
