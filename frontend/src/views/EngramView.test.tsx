/**
 * Reading an engram: what a protected engram withholds, and the guard in front
 * of deleting one.
 *
 * Two things here are destructive if they slip. A `meta/` engram must never
 * offer an Edit link or a Delete button — those engrams update only through
 * their own tool, and the protocol is what the assistant runs on. And
 * deleting takes an engram and its whole history permanently, so it has to sit
 * behind a confirm rather than a single stray click.
 */

import { createContext } from "react";
import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

class FakeApiError extends Error {
  status: number;
  code: string;
  detail?: string;
  constructor(status: number, code: string, detail?: string) {
    super(detail ? `${code}: ${detail}` : code);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

let sent: Array<{ method: string; path: string }> = [];
let engram: Record<string, unknown> = {};
let deleteResponse: () => unknown = () => ({});
/** Set to an error to make the engram load fail. */
let loadFails: Error | null = null;
let navigated: string[] = [];
/** Ids of the headings a jump scrolled to; jsdom has no layout to scroll. */
let scrolledTo: string[] = [];
let requested: URL[] = [];

// Every mock of `../api` must present its whole surface. `mock.module`
// replaces the module for the entire `bun test` run, so a partial mock here
// becomes the module some *other* view imports, and it fails at import time
// with "Export named 'apiDownload' not found" — a long way from the file
// that caused it. Unused entries below are deliberate.
mock.module("../api", () => ({
  ApiError: FakeApiError,
  apiGet: (path: string) => {
    requested.push(new URL(path, "http://localhost"));
    return loadFails ? Promise.reject(loadFails) : Promise.resolve(engram);
  },
  apiSend: (method: string, path: string) => {
    sent.push({ method, path });
    return Promise.resolve(deleteResponse());
  },
  apiDownload: () => Promise.resolve(),
}));

mock.module("../IndexProvider", () => ({
  useIndex: () => ({ refresh: () => Promise.resolve() }),
}));
mock.module("../useMembers", () => ({ useMembers: () => ({ members: null }) }));
// Both exports: AppShell imports the context to provide it, and a mock
// missing it breaks that file at import time (see NewEngram.test.tsx).
mock.module("../useMembersSheet", () => ({
  MembersSheetContext: createContext<unknown>(null),
  useMembersSheet: () => ({ openMembers: () => {} }),
}));
mock.module("react-router-dom", () => ({
  ...require("react-router-dom"),
  useNavigate: () => (to: string) => navigated.push(to),
}));

const { default: EngramView } = await import("./EngramView");

/** Render the view for an engram at `path` in space `space`. */
async function renderEngram(path: string, space = "trip") {
  await renderEngramIn(path, "", space);
}

/** The same, with an optional URL fragment, returning the render result. */
async function renderEngramIn(path: string, hash = "", space = "trip") {
  const result = render(
    <MemoryRouter initialEntries={[`/s/${space}/engram/${path}${hash}`]}>
      <Routes>
        <Route path="/s/:space/engram/*" element={<EngramView />} />
      </Routes>
    </MemoryRouter>,
  );
  await waitFor(() => expect(screen.queryByText("Loading…")).toBeNull());
  return result;
}

beforeEach(() => {
  sent = [];
  requested = [];
  navigated = [];
  scrolledTo = [];
  window.localStorage.clear();
  window.HTMLElement.prototype.scrollIntoView = function scrollIntoView() {
    scrolledTo.push(this.id);
  };
  deleteResponse = () => ({});
  loadFails = null;
  engram = {
    path: "packing.md",
    title: "Packing",
    body: "# Packing\n\nwoollens",
    tags: ["gear"],
    version: 3,
    updated: "2026-08-13T10:00:00Z",
    last_editor: "Wouter",
  };
});

afterEach(cleanup);

test("renders the engram's markdown as HTML", async () => {
  await renderEngram("packing.md");
  expect(screen.getByText("woollens")).toBeDefined();
  expect(screen.getByText("gear")).toBeDefined();
});

for (const path of [
  "folder/vraag?#.md",
  "map/ideeën voor morgen: één.md",
  "a\\..\\..\\b.md",
  "map/%2e%2e/literal%2Fname.md",
  "ordinary/note.md",
]) {
  test(`requests the literal name after URL parsing: ${path}`, async () => {
    const encoded = path.split("/").map(encodeURIComponent).join("/");
    await renderEngram(encoded, "team%20%3F%23%3A");
    expect(requested.map((url) => decodeURIComponent(url.pathname))).toEqual([
      `/api/engrams/team ?#:/${path}`,
    ]);
    expect(requested[0]!.search).toBe("");
    expect(requested[0]!.hash).toBe("");
  });
}

test("refuses dot segments hidden behind encoded separators without a request", async () => {
  await renderEngram("a%2F..%2F..%2Fb.md");
  expect(requested).toEqual([]);
  expect(screen.getByText(/cannot open.*dot segments/i)).toBeDefined();
});

test("an ordinary engram can be edited and deleted", async () => {
  await renderEngram("packing.md");
  expect(screen.getByText("Edit").getAttribute("href")).toBe(
    "/s/trip/e/packing.md",
  );
  expect(screen.getByText("Delete this engram…")).toBeDefined();
});

test("a meta engram offers neither editing nor deletion", async () => {
  // The protocol engram is what the assistant runs on; the web editor must
  // not be a second way to rewrite it.
  engram = { ...engram, path: "meta/protocol.md", title: "Protocol" };
  await renderEngram("meta/protocol.md");
  expect(screen.queryByText("Edit")).toBeNull();
  expect(screen.queryByText("Delete this engram…")).toBeNull();
  expect(screen.getByText(/Protected engram/)).toBeDefined();
});

test("deleting asks first, and says what it takes with it", async () => {
  await renderEngram("packing.md");
  fireEvent.click(screen.getByText("Delete this engram…"));
  // Nothing has been sent yet -- the first click only opens the confirm.
  expect(sent).toEqual([]);
  expect(screen.getByText(/its whole history, permanently/)).toBeDefined();
});

test("cancelling a delete leaves the engram alone", async () => {
  await renderEngram("packing.md");
  fireEvent.click(screen.getByText("Delete this engram…"));
  fireEvent.click(screen.getByText("Cancel"));
  expect(sent).toEqual([]);
  expect(screen.getByText("Delete this engram…")).toBeDefined();
});

test("confirming deletes it and returns to the space", async () => {
  await renderEngram("packing.md");
  fireEvent.click(screen.getByText("Delete this engram…"));
  fireEvent.click(screen.getByText("Delete permanently"));
  await waitFor(() => expect(navigated).toEqual(["/s/trip"]));
  expect(sent).toEqual([
    { method: "DELETE", path: "/api/engrams/trip/packing.md" },
  ]);
});

test("a refused delete says why and leaves the engram in place", async () => {
  deleteResponse = () => {
    throw new FakeApiError(403, "protected", "that engram is protected");
  };
  await renderEngram("packing.md");
  fireEvent.click(screen.getByText("Delete this engram…"));
  fireEvent.click(screen.getByText("Delete permanently"));
  await waitFor(() =>
    expect(screen.getByText("that engram is protected")).toBeDefined(),
  );
  expect(navigated).toEqual([]);
});

test("an engram that will not load says so instead of hanging", async () => {
  loadFails = new FakeApiError(404, "not_found");
  render(
    <MemoryRouter initialEntries={["/s/trip/engram/gone.md"]}>
      <Routes>
        <Route path="/s/:space/engram/*" element={<EngramView />} />
      </Routes>
    </MemoryRouter>,
  );
  await waitFor(() => expect(screen.getByText("not_found")).toBeDefined());
  // Not stuck on the spinner, and offering no actions for an engram that
  // isn't there.
  expect(screen.queryByText("Loading…")).toBeNull();
  expect(screen.queryByText("Delete this engram…")).toBeNull();
});

const LONG_BODY = [
  "intro",
  "# Trip",
  "overview",
  "## Packing",
  "woollens",
  "### Boots",
  "waxed",
  "## Route",
  "northbound",
].join("\n\n");

const FOLDS_KEY = "reef.engram.folds:trip/packing.md";

test("an engram without headings renders as one plain body, with no fold controls", async () => {
  engram = { ...engram, body: "woollens\n\n- socks" };
  const { container } = await renderEngramIn("packing.md");
  const body = container.querySelector(".reading-body");
  expect(body?.innerHTML).toBe("<p>woollens</p>\n<ul>\n<li>socks</li>\n</ul>\n");
  expect(container.querySelector(".reading-layout")).toBeNull();
  expect(screen.queryByText("Collapse all")).toBeNull();
  expect(screen.queryByRole("navigation", { name: "Contents" })).toBeNull();
});

test("folding a heading hides its section up to the next heading of the same level", async () => {
  engram = { ...engram, body: LONG_BODY };
  await renderEngramIn("packing.md");
  const toggle = screen.getByRole("button", { name: "Collapse Packing" });
  expect(toggle.getAttribute("aria-expanded")).toBe("true");

  fireEvent.click(toggle);
  expect(screen.queryByText("woollens")).toBeNull();
  expect(screen.queryByText("waxed")).toBeNull();
  expect(screen.queryByRole("heading", { name: /Boots/ })).toBeNull();
  expect(screen.getByText("northbound")).toBeDefined();
  const folded = screen.getByRole("button", { name: "Expand Packing" });
  expect(folded.getAttribute("aria-expanded")).toBe("false");

  fireEvent.click(folded);
  expect(screen.getByText("woollens")).toBeDefined();
  expect(screen.getByText("waxed")).toBeDefined();
});

test("one control folds every section, then unfolds them all", async () => {
  engram = { ...engram, body: LONG_BODY };
  await renderEngramIn("packing.md");
  fireEvent.click(screen.getByText("Collapse all"));
  expect(screen.getByText("intro")).toBeDefined();
  expect(screen.queryByText("overview")).toBeNull();
  expect(screen.queryByText("northbound")).toBeNull();

  fireEvent.click(screen.getByText("Expand all"));
  expect(screen.getByText("overview")).toBeDefined();
  expect(screen.getByText("waxed")).toBeDefined();
  expect(screen.getByText("northbound")).toBeDefined();
});

test("folds are remembered per engram, and restored on the next visit", async () => {
  engram = { ...engram, body: LONG_BODY };
  await renderEngramIn("packing.md");
  fireEvent.click(screen.getByRole("button", { name: "Collapse Route" }));
  expect(JSON.parse(window.localStorage.getItem(FOLDS_KEY) ?? "null")).toEqual(["route"]);

  cleanup();
  await renderEngramIn("packing.md");
  expect(screen.queryByText("northbound")).toBeNull();
  expect(screen.getByText("woollens")).toBeDefined();
});

test("the table of contents appears from three headings, and lists them all", async () => {
  engram = { ...engram, body: "# One\n\na\n\n## Two\n\nb" };
  await renderEngramIn("packing.md");
  expect(screen.queryByRole("navigation", { name: "Contents" })).toBeNull();
  // Two headings still fold.
  expect(screen.getByRole("button", { name: "Collapse Two" })).toBeDefined();

  cleanup();
  engram = { ...engram, body: LONG_BODY };
  await renderEngramIn("packing.md");
  const nav = screen.getByRole("navigation", { name: "Contents" });
  const links = Array.from(nav.querySelectorAll("a"));
  expect(links.map((link) => link.textContent)).toEqual([
    "Trip",
    "Packing",
    "Boots",
    "Route",
  ]);
  expect(links.map((link) => link.getAttribute("href"))).toEqual([
    "/s/trip/engram/packing.md#trip",
    "/s/trip/engram/packing.md#packing",
    "/s/trip/engram/packing.md#boots",
    "/s/trip/engram/packing.md#route",
  ]);
});

test("a jump from the table of contents unfolds the section first, and marks it", async () => {
  engram = { ...engram, body: LONG_BODY };
  const { container } = await renderEngramIn("packing.md");
  fireEvent.click(screen.getByText("Collapse all"));
  expect(container.querySelector("#boots")).toBeNull();

  const nav = screen.getByRole("navigation", { name: "Contents" });
  fireEvent.click(within(nav).getByText("Boots"));
  await waitFor(() => expect(scrolledTo).toEqual(["boots"]));
  expect(screen.getByText("waxed")).toBeDefined();
  // Only what was in the way is unfolded: Route keeps its fold.
  expect(screen.queryByText("northbound")).toBeNull();
  expect(
    within(nav).getByText("Boots").getAttribute("aria-current"),
  ).toBe("location");
  expect(document.activeElement?.id).toBe("boots");
});

test("a URL fragment naming a folded heading unfolds it and scrolls there", async () => {
  engram = { ...engram, body: LONG_BODY };
  window.localStorage.setItem(FOLDS_KEY, JSON.stringify(["trip", "packing"]));
  await renderEngramIn("packing.md", "#boots");
  await waitFor(() => expect(scrolledTo).toEqual(["boots"]));
  expect(screen.getByText("waxed")).toBeDefined();
});

test("the page still folds when storage is unavailable", async () => {
  const original = Object.getOwnPropertyDescriptor(window, "localStorage");
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    get() {
      throw new Error("denied");
    },
  });
  try {
    engram = { ...engram, body: LONG_BODY };
    await renderEngramIn("packing.md");
    fireEvent.click(screen.getByRole("button", { name: "Collapse Route" }));
    expect(screen.queryByText("northbound")).toBeNull();
  } finally {
    delete (window as unknown as Record<string, unknown>).localStorage;
    if (original) Object.defineProperty(window, "localStorage", original);
  }
});

// --- wiki links ------------------------------------------------------------

test("a click on a wiki link navigates inside the app", async () => {
  engram = { ...engram, body: "See [[family:plan.md|the plan]]." };
  await renderEngram("packing.md");
  const link = screen.getByText("the plan").closest("a")!;
  expect(link.getAttribute("href")).toBe("/app/s/family/engram/plan.md");
  // Not prevented means the browser would load the address: a full reload.
  expect(fireEvent.click(link)).toBe(false);
  expect(navigated).toEqual(["/s/family/engram/plan.md"]);
});

test("a wiki link in a heading of a folding engram navigates too", async () => {
  engram = { ...engram, body: "# Trip to [[route.md]]\n\nSee [[boots.md]]." };
  await renderEngram("packing.md");
  fireEvent.click(screen.getByText("route"));
  fireEvent.click(screen.getByText("boots"));
  expect(navigated).toEqual(["/s/trip/engram/route.md", "/s/trip/engram/boots.md"]);
});

test("a modified or middle click on a wiki link is left to the browser", async () => {
  engram = { ...engram, body: "See [[plan.md]]." };
  await renderEngram("packing.md");
  const link = screen.getByText("plan");
  for (const init of [
    { metaKey: true },
    { ctrlKey: true },
    { shiftKey: true },
    { altKey: true },
    { button: 1 },
  ]) {
    expect(fireEvent.click(link, init)).toBe(true);
  }
  expect(navigated).toEqual([]);
});

test("a web link in the body is not taken over", async () => {
  engram = { ...engram, body: "[site](https://example.com) and [inside](/s/trip/engram/x.md)" };
  await renderEngram("packing.md");
  expect(fireEvent.click(screen.getByText("site"))).toBe(true);
  expect(fireEvent.click(screen.getByText("inside"))).toBe(true);
  expect(navigated).toEqual([]);
});

test("names the artifacts made from this engram", async () => {
  engram.artifacts = [{ title: "Bag chart", artifact: "a1", ref: "trip/artifact/a1" }];
  await renderEngram("packing.md");
  expect(screen.getByRole("link", { name: "Bag chart" }).getAttribute("href")).toBe(
    "/s/trip/artifact/a1",
  );
});
