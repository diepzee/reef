/** Home: a search over everything, and what a person needs to go on. */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";

import type { HomeData, Thing, Thread } from "../home";
import { wholeApi } from "../testApi";

let feedback = "";
let indexError: string | null = null;
let shared: unknown[] = [];
let engrams: unknown[] = [];
let home: HomeData | null = null;
let asked: string[] = [];
/** When set, a request for a list waits. */
let hold: Promise<void> | null = null;

const engram = (title: string, space = "trip"): Thing => ({ kind: "engram", space, path: `${title}.md`, title });
const chart: Thing = { kind: "artifact", space: "trip", id: "a1", title: "Chart", artifact_kind: "html" };
const pdf: Thing = { kind: "file", space: "trip", key: "attachments/f1", filename: "ticket.pdf", mime: "application/pdf" };

function conversation(size: number, client = "claude"): Thread {
  return {
    client,
    at: new Date().toISOString(),
    items: Array.from({ length: size }, (_, at) => ({ ...engram(`${client} ${at + 1}`), change: at === 0 ? "new" : null })),
  };
}

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: class extends Error {},
  apiGet: (path: string) => {
    if (path === "/api/connect") return Promise.resolve({ feedback });
    if (path === "/api/shared") return Promise.resolve({ shared });
    if (path === "/api/folders") return Promise.resolve({ spaces: [] });
    if (path.startsWith("/api/home?")) return home ? Promise.resolve(home) : Promise.reject(new Error("no"));
    asked.push(path);
    const found = {
      total: engrams.length,
      kind_counts: { engram: engrams.length, artifact: 0, file: 0 },
      items: engrams,
    };
    return hold ? hold.then(() => found) : Promise.resolve(found);
  },
}));

mock.module("../IndexProvider", () => ({
  useIndex: () => ({ index: null, rawIndex: null, error: indexError, refresh: () => Promise.resolve() }),
}));

const { default: Home } = await import("./Home");

function show(address = "/") {
  const router = createMemoryRouter([{ path: "*", element: <Home /> }], { initialEntries: [address] });
  render(<RouterProvider router={router} />);
  return router;
}

beforeEach(() => {
  asked = [];
  hold = null;
  home = {
    news: { changes: [], more: 0, dreams: null, week: false },
    often: [],
    threads: [],
    counts: { total: 9, new: 0, unused: 0 },
  };
  feedback = "";
  indexError = null;
  shared = [{
    share_id: "sh-1", title: "Team roadmap", description: "Milestones", kind: "react", version: 2,
    created_at: "2026-12-24T07:08:29Z", level: "edit",
  }];
  engrams = [{
    kind: "engram", match: null, page: null,
    engram: { space: "trip", path: "tent.md", title: "Tent", description: "", tags: [], updated: "2026-12-24T07:08:29" },
  }];
});

afterEach(cleanup);

test("it starts without the list, which one link opens", async () => {
  show();
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Home");
  const all = await screen.findByRole("link", { name: "See everything" });
  await screen.findByRole("heading", { name: "Shared with you" });
  expect(screen.queryByText(/Since yesterday/) === null).toBe(true);
  expect(screen.queryAllByRole("heading", { level: 2 }).map((each) => each.textContent)).toEqual(["Shared with you"]);
  expect(asked).toEqual([]);
  fireEvent.click(all);
  expect((await screen.findByTitle("Tent")).closest("li")!.textContent).toContain("trip");
  fireEvent.click(screen.getByRole("link", { name: "Back to Home" }));
  expect(await screen.findByRole("link", { name: "See everything" })).toBeTruthy();
});

test("news tells who changed what and where, and what a dream did", async () => {
  home!.news = {
    changes: [
      { author: "Sam", space: "trip", things: [chart, engram("Route")], more: 3 },
      { author: null, space: "club", things: [engram("x".repeat(90), "club")], more: 0 },
    ],
    more: 4,
    dreams: { count: 1, changes: { link: 2 } },
    week: false,
  };
  show();
  const news = (await screen.findByText(/Since yesterday/)).textContent;
  expect(news).toBe(
    `Since yesterday, Sam changed Chart, Route and 3 more in trip. Somebody changed ${"x".repeat(45)}… in club. `
    + "Four other things changed too. A dream added two links.",
  );
  expect(screen.getByRole("link", { name: "Chart" }).getAttribute("href")).toBe("/s/trip/artifact/a1");
  expect(screen.getByRole("link", { name: "trip" }).getAttribute("href")).toBe("/s/trip");
  expect(screen.getByRole("link", { name: "added two links" }).getAttribute("href")).toBe("/dreams");
});

test("news of the week says so", async () => {
  home!.news = { changes: [{ author: "Sam", space: "trip", things: [chart], more: 0 }], more: 0, dreams: null, week: true };
  show();
  expect((await screen.findByText(/This week/)).textContent).toBe("This week, Sam changed Chart in trip.");
});

test("what is used most says its kind and how often", async () => {
  home!.often = [{ ...pdf, uses: 8 }, { ...engram("Route"), uses: 2 }];
  show();
  const often = within(await screen.findByRole("region", { name: "You keep coming back to" }));
  expect(often.getByRole("button").textContent).toBe("File: ticket.pdf, 8 times in 30 days");
  expect(often.getByRole("link").textContent).toBe("Engram: Route, 2 times in 30 days");
  expect(often.getByRole("link").getAttribute("href")).toBe("/s/trip/engram/Route.md");
});

test("a long conversation opens in place, and the keys go on where it opened", async () => {
  home!.threads = [conversation(6)];
  show();
  expect((await screen.findByRole("heading", { level: 3 })).textContent).toStartWith("Claude Today, ");
  expect(screen.getByText("In trip: changed one thing, read five.")).toBeTruthy();
  const list = within(screen.getByRole("list", { name: /^Claude Today/ }));
  expect(list.getAllByRole("link").length).toBe(4);
  expect(list.getAllByRole("link")[0]!.textContent).toBe("Engram: claude 1, new");
  fireEvent.click(list.getByRole("button", { name: /^\+2 more from Claude, Today/ }));
  expect(list.getAllByRole("link").length).toBe(6);
  expect(document.activeElement?.textContent).toBe("Engram: claude 5");
});

test("earlier conversations come after six", async () => {
  home!.threads = Array.from({ length: 8 }, () => conversation(1, "codex"));
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Earlier conversations" }));
  expect(screen.getAllByRole("heading", { level: 3 }).length).toBe(8);
  expect(screen.queryByRole("button", { name: "Earlier conversations" }) === null).toBe(true);
});

test("each number opens the list it counts", async () => {
  home!.counts = { total: 9, new: 1, unused: 26 };
  show();
  expect((await screen.findByRole("link", { name: "1 new thing" })).getAttribute("href")).toBe("/?list=new");
  fireEvent.click(screen.getByRole("link", { name: "26 engrams" }));
  expect(await screen.findByRole("heading", { name: "Not opened for a month" })).toBeTruthy();
  await screen.findByTitle("Tent");
  expect(asked.map((path) => new URLSearchParams(path.split("?")[1]).get("only"))).toEqual(["unused"]);
  expect(screen.queryByText("Team roadmap") === null).toBe(true);
});

test("a search takes the place of the rest, also of what was shared", async () => {
  show();
  await screen.findByRole("link", { name: "See everything" });
  const box = screen.getByRole("searchbox", { name: "Search everything" });
  box.focus();
  fireEvent.change(box, { target: { value: "roadmap" } });
  await waitFor(() => expect(screen.queryByText("See everything") === null).toBe(true));
  expect(document.activeElement === screen.getByRole("searchbox")).toBe(true);
  expect((await screen.findByRole("link", { name: "Team roadmap" })).getAttribute("href")).toBe("/shared/sh-1");
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "tent" } });
  await waitFor(() => expect(screen.queryByText("Team roadmap") === null).toBe(true));
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "" } });
  expect(await screen.findByRole("link", { name: "See everything" })).toBeTruthy();
});

test("among engrams or files only, no shared artifact is shown", async () => {
  show("/?kind=file");
  await screen.findByTitle("Tent");
  expect(screen.queryByText("Team roadmap") === null).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: /^All/ }));
  expect(await screen.findByText("Team roadmap")).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Everything" })).toBeTruthy();
});

test("when Home cannot be loaded, the list still can", async () => {
  home = null;
  show();
  expect((await screen.findByRole("alert")).textContent).toContain("Home could not be loaded");
  expect(await screen.findByText("Team roadmap")).toBeTruthy();
  fireEvent.click(screen.getByRole("link", { name: "see everything" }));
  expect(await screen.findByTitle("Tent")).toBeTruthy();
});

test("an empty reef points to where things come from", async () => {
  home!.counts.total = 0;
  shared = [];
  show();
  const link = await screen.findByRole("link", { name: "Connect an assistant" });
  expect(link.getAttribute("href")).toBe("/connect");
});

test("the first steps are offered while they are not done", async () => {
  show();
  await screen.findByRole("link", { name: "See everything" });
  expect(screen.queryByText(/first answer/) === null).toBe(true);
  cleanup();
  feedback = "waiting";
  show();
  expect((await screen.findByText(/first answer/)).closest("a")!.getAttribute("href")).toBe("/connect");
});

test("spaces that could not be loaded are explained", () => {
  indexError = "Could not load your spaces.";
  show();
  expect(screen.getByText("Could not load your spaces.")).toBeTruthy();
});

test("one list never stands under the name of another", async () => {
  home!.counts = { total: 9, new: 1, unused: 2 };
  show();
  fireEvent.click(await screen.findByRole("link", { name: "1 new thing" }));
  await screen.findByTitle("Tent");
  fireEvent.click(screen.getByRole("link", { name: "Back to Home" }));
  hold = new Promise(() => {});
  fireEvent.click(await screen.findByRole("link", { name: "2 engrams" }));
  const heading = await screen.findByRole("heading", { name: "Not opened for a month" });
  expect(screen.queryByTitle("Tent") === null).toBe(true);
  // The link that was clicked is gone, so the list gets the keys.
  expect(document.activeElement === heading).toBe(true);
});

test("Back returns to Home after a search", async () => {
  const router = show();
  await screen.findByRole("link", { name: "See everything" });
  for (const words of ["te", "tent"]) {
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: words } });
    await waitFor(() => expect(asked.some((path) => path.includes(`q=${words}`) && path.endsWith(words))).toBe(true));
  }
  await act(() => router.navigate(-1));
  expect(await screen.findByRole("link", { name: "See everything" })).toBeTruthy();
  expect((screen.getByRole("searchbox") as HTMLInputElement).value).toBe("");
});

test("what was opened on Home is still open after Back", async () => {
  home!.threads = [conversation(6)];
  const router = show();
  fireEvent.click(await screen.findByRole("button", { name: /^\+2 more/ }));
  await screen.findByText("claude 6");
  fireEvent.click(screen.getByRole("link", { name: "See everything" }));
  await screen.findByTitle("Tent");
  await act(() => router.navigate(-1));
  expect(await screen.findByText("claude 6")).toBeTruthy();
});

test("Home is fresh when somebody returns to it", async () => {
  show();
  await screen.findByRole("link", { name: "See everything" });
  home = { ...home!, counts: { total: 9, new: 3, unused: 0 } };
  fireEvent(document, new window.Event("visibilitychange"));
  expect(await screen.findByRole("link", { name: "3 new things" })).toBeTruthy();
  fireEvent.click(screen.getByRole("link", { name: "See everything" }));
  await screen.findByTitle("Tent");
  home = { ...home!, counts: { total: 9, new: 4, unused: 0 } };
  fireEvent.click(screen.getByRole("link", { name: "Back to Home" }));
  expect(await screen.findByRole("link", { name: "4 new things" })).toBeTruthy();
});
