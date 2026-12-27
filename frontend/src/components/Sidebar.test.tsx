/** The sidebar: the places one can go to, and nothing that is in them. */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

let index: unknown = null;

mock.module("../IndexProvider", () => ({
  useIndex: () => ({ index, error: null, refresh: () => Promise.resolve() }),
}));

const { Sidebar } = await import("./Sidebar");

/** Render the sidebar as seen from `path`. */
function renderSidebar(path = "/", props: Partial<Parameters<typeof Sidebar>[0]> = {}) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Sidebar {...props} />
    </MemoryRouter>,
  );
}

function space(alias: string, people?: number) {
  return { alias, version: 1, engrams: [{ path: "route.md", title: "Route" }], attachments: [], people };
}

/** The rows that are marked as the page one is on. */
const active = () => [...document.querySelectorAll(".active")].map((row) => row.textContent || row.getAttribute("aria-label"));

beforeEach(() => {
  index = { spaces: [space("personal", 1), space("trip", 2), space("my team", 1)] };
});

afterEach(cleanup);

test("every space is a link that says who sees it", () => {
  renderSidebar();
  const links = [...document.querySelectorAll(".side-item")].map((link) => [link.textContent, link.getAttribute("href")]);
  expect(links).toEqual([
    ["Home", "/"],
    ["Graph", "/graph"],
    ["Dream journal", "/dreams"],
    ["personalonly you", "/s/personal"],
    ["trip2 people", "/s/trip"],
    ["my team1 person", "/s/my%20team"],
  ]);
});

test("nothing in it opens, and it lists nothing that is in a space", () => {
  renderSidebar("/s/trip/engram/route.md");
  expect(screen.queryByRole("button")).toBeNull();
  expect(screen.queryByText("Route")).toBeNull();
});

test("a new space and an invite are one click away", () => {
  renderSidebar();
  expect(screen.getByText(/New space/).getAttribute("href")).toBe("/spaces/new");
  expect(screen.getByText(/Invite someone/).getAttribute("href")).toBe("/invite");
});

test("without spaces, and before they are loaded, the actions are there", () => {
  index = { spaces: [] };
  renderSidebar();
  expect(screen.getByText(/New space/)).toBeTruthy();
  cleanup();
  index = null;
  renderSidebar();
  expect(screen.getByText(/New space/)).toBeTruthy();
});

test("the place one is in is marked, also inside a folder or an engram of it", () => {
  for (const [path, place] of [
    ["/", "Home"],
    ["/graph", "Graph"],
    ["/dreams", "Dream journal"],
    ["/s/trip", "trip2 people"],
    ["/s/trip?folder=rome", "trip2 people"],
    ["/s/trip/engram/route.md", "trip2 people"],
    ["/s/my%20team/artifact/a1", "my team1 person"],
  ]) {
    renderSidebar(path);
    expect(active()).toEqual([place!]);
    expect(document.querySelectorAll("[aria-current=page]")).toHaveLength(1);
    cleanup();
  }
  renderSidebar("/invite");
  expect(active()).toEqual([]);
});

test("choosing a place closes the drawer it is in", () => {
  const closed = mock(() => {});
  renderSidebar("/", { onNavigate: closed });
  fireEvent.click(screen.getByText("trip"));
  fireEvent.click(screen.getByText("Dream journal"));
  expect(closed).toHaveBeenCalledTimes(2);
});

test("the narrow bar has the same places, and its Spaces button opens the list", () => {
  const opened = mock(() => {});
  renderSidebar("/s/trip", { collapsed: true, onExpand: opened });
  const links = screen.getAllByRole("link").map((link) => [link.getAttribute("aria-label"), link.getAttribute("href")]);
  expect(links).toEqual([
    ["Home", "/"],
    ["Graph", "/graph"],
    ["Dream journal", "/dreams"],
    ["New space", "/spaces/new"],
    ["Invite someone to reef", "/invite"],
  ]);
  expect(active()).toEqual(["Spaces"]);
  fireEvent.click(screen.getByRole("button", { name: "Spaces" }));
  expect(opened).toHaveBeenCalledTimes(1);
});
