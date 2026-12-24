/** Public `/a#<token>` page: token stays out of URLs/storage/title, uniform refusal, report. */

import { afterEach, beforeEach, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

import { FAULT_TEXT, RATE_LIMITED_TEXT, REFUSAL_TEXT, ShareApp, VISITOR_DISCLAIMER } from "./ShareApp";

const realFetch = globalThis.fetch;
let calls: Array<{ url: string; init?: RequestInit }> = [];
let nextResponse: () => Response = () => new Response(null, { status: 404 });

beforeEach(() => {
  calls = [];
  window.localStorage.clear();
  window.sessionStorage.clear();
  document.title = "Reef";
  window.location.hash = "#tok_secret_value_1234567890";
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(input), init });
    return nextResponse();
  }) as typeof fetch;
});

afterEach(() => {
  cleanup();
  globalThis.fetch = realFetch;
  window.location.hash = "";
});

test("share/index.html contains no inline script or style", () => {
  const html = readFileSync(join(import.meta.dir, "index.html"), "utf8");
  expect(html).not.toMatch(/<style\b/i);
  expect(html).not.toMatch(/\sstyle=/i);
  expect(html).toContain('href="/a/assets/share.css"');
  expect(html).toContain('src="/a/assets/share.js"');
});

test("sends token in POST body only, renders content, and keeps token out of title/storage", async () => {
  nextResponse = () =>
    new Response(
      JSON.stringify({
        title: "Public chart",
        description: "Quarterly totals",
        kind: "html",
        source: "<h1>Totals</h1>",
        version: 1,
        created_at: "2026-12-24T10:00:00Z",
        view_origin: "https://view.reefwith.me",
      }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );

  const { container } = render(<ShareApp />);
  expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Public chart");
  expect(screen.getByText(VISITOR_DISCLAIMER)).toBeTruthy();

  expect(calls.length).toBe(1);
  expect(calls[0]!.url).toBe("/api/shared/link");
  expect(calls[0]!.init?.method).toBe("POST");
  expect(calls[0]!.init?.credentials).toBe("omit");
  expect(calls[0]!.init?.referrerPolicy).toBe("no-referrer");
  expect(calls[0]!.init?.body).toBe(JSON.stringify({ token: "tok_secret_value_1234567890" }));
  expect(document.title).toBe("Public chart — Reef");
  expect(document.title).not.toContain("tok_secret");
  expect(window.localStorage.length).toBe(0);
  expect(window.sessionStorage.length).toBe(0);
  expect(container.querySelector("iframe")!.getAttribute("src")).toBe("https://view.reefwith.me/frame");

  // Report sends fixed reason + token in POST body.
  nextResponse = () => new Response(null, { status: 204 });
  fireEvent.click(screen.getByRole("button", { name: "Report this page" }));
  fireEvent.click(screen.getByLabelText("Private information"));
  fireEvent.click(screen.getByRole("button", { name: "Send report" }));
  await waitFor(() => expect(screen.getByText(/Your report has been sent/)).toBeTruthy());
  expect(calls[1]!.url).toBe("/api/shared/link/report");
  expect(calls[1]!.init?.body).toBe(
    JSON.stringify({ token: "tok_secret_value_1234567890", reason: "private" }),
  );
});

test("429 answers with the rate-limit message while every other refusal keeps one text", async () => {
  window.location.hash = "#tok_busy";
  nextResponse = () => new Response(null, { status: 429 });
  render(<ShareApp />);
  expect(await screen.findByText(RATE_LIMITED_TEXT)).toBeTruthy();
  cleanup();

  window.location.hash = "";
  render(<ShareApp />);
  expect(await screen.findByText(REFUSAL_TEXT)).toBeTruthy();
  expect(calls.length).toBe(1);
  cleanup();

  for (const status of [404, 410]) {
    window.location.hash = "#tok_bad";
    nextResponse = () => new Response(null, { status });
    render(<ShareApp />);
    expect(await screen.findByText(REFUSAL_TEXT)).toBeTruthy();
    cleanup();
  }
});

test("while view_origin is null, frame kinds show their source", async () => {
  nextResponse = () =>
    new Response(
      JSON.stringify({
        title: "No viewer yet",
        description: "Demo",
        kind: "react",
        source: "export default () => <div/>",
        version: 1,
        created_at: "2026-12-24T10:00:00Z",
        view_origin: null,
      }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );

  const { container } = render(<ShareApp />);
  expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("No viewer yet");
  expect(container.querySelector("iframe")).toBeNull();
  expect(container.querySelector("pre code")!.textContent).toBe("export default () => <div/>");
});

function markdownResponse(source: string): Response {
  return new Response(
    JSON.stringify({
      title: "Plan",
      description: "Demo",
      kind: "markdown",
      source,
      version: 1,
      created_at: "2026-12-24T10:00:00Z",
      view_origin: null,
    }),
    { status: 200, headers: { "Content-Type": "application/json" } },
  );
}

test("a table of contents jumps to its heading and leaves the token alone", async () => {
  nextResponse = () => markdownResponse("[Go](#de-kosten)\n\n## De kosten\n\nVeel.");
  render(<ShareApp />);
  const heading = await screen.findByRole("heading", { name: "De kosten" });
  let jumped = 0;
  heading.scrollIntoView = () => void jumped++;
  expect(fireEvent.click(screen.getByRole("link", { name: "Go" }))).toBe(false);
  expect(jumped).toBe(1);
  expect(window.location.hash).toBe("#tok_secret_value_1234567890");
  expect(calls.length).toBe(1);
});

test("offline or a server fault offers to try again instead of calling the link dead", async () => {
  nextResponse = () => {
    throw new TypeError("offline");
  };
  render(<ShareApp />);
  expect(await screen.findByText(FAULT_TEXT)).toBeTruthy();
  nextResponse = () => new Response(null, { status: 503 });
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(calls.length).toBe(2));
  expect(await screen.findByText(FAULT_TEXT)).toBeTruthy();
  nextResponse = () => markdownResponse("Hello");
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Hello")).toBeTruthy();
});

test("public page renders slides with hash-safe jump links and sheets with evaluated formulas", async () => {
  nextResponse = () =>
    new Response(
      JSON.stringify({
        title: "Deck",
        description: "Two slides",
        kind: "slides",
        source: "[Jump](#topic)\n\n## Topic\n---\n# Slide 2",
        version: 1,
        created_at: "2026-12-24T10:00:00Z",
        view_origin: null,
      }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  render(<ShareApp />);
  const heading = await screen.findByRole("heading", { name: "Topic" });
  let jumped = 0;
  heading.scrollIntoView = () => void jumped++;
  expect(fireEvent.click(screen.getByRole("link", { name: "Jump" }))).toBe(false);
  expect(jumped).toBe(1);
  expect(window.location.hash).toBe("#tok_secret_value_1234567890");
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(await screen.findByRole("heading", { name: "Slide 2" })).toBeTruthy();
  cleanup();

  nextResponse = () =>
    new Response(
      JSON.stringify({
        title: "Numbers",
        description: "Quarterly",
        kind: "sheet",
        source: "A,B\n10,=A2*3",
        version: 1,
        created_at: "2026-12-24T10:00:00Z",
        view_origin: null,
      }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  render(<ShareApp />);
  expect(await screen.findByText("30")).toBeTruthy();
  expect(screen.getByText("Sheet · v1")).toBeTruthy();
});

test("Stage 5: public link with keeps_data uses /frame/data and shows read-only notice", async () => {
  nextResponse = () =>
    new Response(
      JSON.stringify({
        title: "Shared tracker",
        description: "Team entries",
        kind: "html",
        source: "<p>Tracker</p>",
        version: 2,
        created_at: "2026-12-24T10:00:00Z",
        view_origin: "https://view.reefwith.me",
        data: { shows: true },
      }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  const { container } = render(<ShareApp />);
  expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Shared tracker");
  expect(container.querySelector("iframe")!.getAttribute("src")).toBe(
    "https://view.reefwith.me/frame/data",
  );
  expect(screen.getByText(/shows saved shared data/i)).toBeTruthy();
  // Link visitor is never asked for consent.
  expect(screen.queryByRole("button", { name: "Allow" })).toBeNull();
  cleanup();

  nextResponse = () =>
    new Response(
      JSON.stringify({
        title: "Hidden data tracker",
        description: "Team entries",
        kind: "html",
        source: "<p>Tracker</p>",
        version: 2,
        created_at: "2026-12-24T10:00:00Z",
        view_origin: "https://view.reefwith.me",
        data: { shows: false },
      }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  const res2 = render(<ShareApp />);
  expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Hidden data tracker");
  expect(res2.container.querySelector("iframe")!.getAttribute("src")).toBe(
    "https://view.reefwith.me/frame/data",
  );
  expect(screen.getByText(/Saved data is not shared on this link/i)).toBeTruthy();
});
