import { afterEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { wholeApi } from "../testApi";

// Other suites replace api for the whole Bun process. These tests exercise the
// real request/error adapter through fetch, so restore all exports before import.
mock.module("../api", () => ({ ...wholeApi }));
const { TripCopy } = await import("./TripExample");

const originalFetch = globalThis.fetch;
const preview = { revision: "north-quay-v1", title: "Synthetic trip", body: "## Plan\n\nMeet by the west door.", question: "Where do we meet?", copyable: true, copy: null };
const copy = { path: "trip-example-test.md", title: preview.title, body: preview.body };
afterEach(() => { cleanup(); globalThis.fetch = originalFetch; });
const show = () => render(<MemoryRouter><TripCopy account="synthetic" /></MemoryRouter>);

test("preview requires a separate confirmation; cancellation has no mutation", async () => {
  const methods: string[] = [];
  globalThis.fetch = (async (_url, init) => { methods.push(init?.method ?? "GET"); return Response.json(preview); }) as typeof fetch;
  show();
  await screen.findByRole("button", { name: "Create private copy in Personal" });
  expect(methods).toEqual(["GET"]);
  expect(screen.getByRole("link", { name: "Cancel — return to the example" }).getAttribute("href")).toBe("/examples/trip");
  expect(screen.getByText(/Only you and assistants/)).toBeDefined();
});

test("duplicate clicks send one confirmation and success offers the owned source", async () => {
  let posts = 0;
  let resolveCopy!: (response: Response) => void;
  globalThis.fetch = (async (_url, init) => {
    if (init?.method === "POST") {
      posts++;
      expect(JSON.parse(init.body as string)).toEqual({ revision: preview.revision, confirm: true });
      return new Promise<Response>(resolve => { resolveCopy = resolve; });
    }
    return Response.json(preview);
  }) as typeof fetch;
  show();
  const button = await screen.findByRole("button", { name: "Create private copy in Personal" });
  fireEvent.click(button); fireEvent.click(button);
  expect(posts).toBe(1);
  resolveCopy(Response.json({ copy }));
  await screen.findByRole("heading", { name: "Your private trip copy" });
  expect(screen.getByRole("link", { name: "Open or edit your copy" }).getAttribute("href")).toBe("/s/personal/engram/trip-example-test.md");
  expect(screen.queryByRole("button", { name: "Create private copy in Personal" })).toBeNull();
});

test("a lost response can retry, while revoked permission requires a fresh preview", async () => {
  let posts = 0;
  globalThis.fetch = (async (_url, init) => {
    if (init?.method === "POST") {
      if (++posts === 1) throw new Error("offline");
      return Response.json({ error: "copy_disabled" }, { status: 403 });
    }
    return Response.json(preview);
  }) as typeof fetch;
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Create private copy in Personal" }));
  await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("will not duplicate"));
  fireEvent.click(screen.getByRole("button", { name: "Create private copy in Personal" }));
  await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("no longer available"));
  expect(screen.queryByRole("button", { name: "Create private copy in Personal" })).toBeNull();
  expect(screen.getByRole("button", { name: "Reload preview" })).toBeDefined();
});

test("refreshing an existing copy never posts or replaces its edited text", async () => {
  const methods: string[] = [];
  globalThis.fetch = (async (_url, init) => { methods.push(init?.method ?? "GET"); return Response.json({ ...preview, copy: { ...copy, body: "My revised plan." } }); }) as typeof fetch;
  show();
  await screen.findByRole("heading", { name: "Your private trip copy" });
  expect(screen.getByText("My revised plan.")).toBeDefined();
  expect(methods).toEqual(["GET"]);
});


test("owned trip source offers sharing only after feedback and explicit invitation choices", async () => {
  window.localStorage.clear();
  const invitations: Record<string, unknown>[] = [];
  let options = 0;
  globalThis.fetch = (async (url, init) => {
    const path = String(url);
    if (path === "/api/examples/trip") return Response.json({ ...preview, copy });
    if (path === "/api/connect") return Response.json({ tracked: false, connected: true, started: false });
    if (path === "/api/jumpstart") return Response.json({ error: "disabled" }, { status: 404 });
    if (path === "/api/note-invitations/options") { options++; return Response.json({ spaces: ["team"] }); }
    if (path === "/api/note-invitations") {
      invitations.push(JSON.parse(init!.body as string));
      return Response.json({ token: "reviewed", text: copy.body, recipient: "synthetic@example.test", destination: "team", path: copy.path, effect: "The original moves to the shared space.", access: "All members can read it.", members: [] });
    }
    throw new Error(`Unexpected request ${path}`);
  }) as typeof fetch;
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Check with an assistant (optional)" }));
  const yes = await screen.findByRole("button", { name: "Yes" });
  expect(screen.queryByText("Invite a colleague from this note")).toBeNull();
  expect(options).toBe(0); expect(invitations).toHaveLength(0);
  fireEvent.click(yes);
  fireEvent.click(await screen.findByRole("button", { name: "Invite a colleague from this note" }));
  await waitFor(() => expect(options).toBe(1));
  expect(screen.getByText(`Source: personal/${copy.path}`)).toBeDefined();
  expect(invitations).toHaveLength(0);
  fireEvent.change(screen.getByLabelText("Recipient email"), { target: { value: "synthetic@example.test" } });
  fireEvent.click(screen.getByRole("button", { name: "Review sharing" }));
  await screen.findByRole("button", { name: "Confirm sharing and invitation" });
  expect(invitations).toEqual([{ space: "personal", path: copy.path, destination: "team", email: "synthetic@example.test" }]);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(invitations).toHaveLength(1);
  expect(screen.queryByRole("button", { name: "Confirm sharing and invitation" })).toBeNull();
});
