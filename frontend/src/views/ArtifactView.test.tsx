/** The page of an artifact: its source is shown as text and never runs. */

import { createContext } from "react";
import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import type { Me } from "../types";
import { MeContext } from "../useMe";
import { wholeApi } from "../testApi";

class FakeApiError extends Error {
  status: number;
  code: string;
  detail?: string;
  constructor(code: string, detail?: string, status = 400) {
    super(code);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

const ID = "96b5e839-0810-4f0d-9a8b-022c690728bb";
let artifact: Record<string, unknown> = {};
let fails: Error | null = null;
let requested: string[] = [];
let sent: unknown[][] = [];
let navigated: string[] = [];
let sendFails: Error | null = null;
let versions: Record<string, unknown>[] = [];
let sharesPayload: Record<string, unknown> = { shares: [], blocked: false, may_share: false };
let shareCreateResponse: Record<string, unknown> = {};
let putResponse: Record<string, unknown> | null = null;
let folderSpaces: Record<string, unknown>[] = [];

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: FakeApiError,
  apiGet: (path: string) => {
    requested.push(path);
    if (fails) return Promise.reject(fails);
    if (path === "/api/folders") return Promise.resolve({ spaces: folderSpaces });
    if (path.endsWith("/versions")) return Promise.resolve({ versions });
    if (path.endsWith("/shares")) return Promise.resolve(sharesPayload);
    if (path.includes("/comments")) return Promise.resolve({ comments: [], next: null, remaining: 0 });
    return Promise.resolve(artifact);
  },
  apiSend: (...call: unknown[]) => {
    sent.push(call);
    if (sendFails) return Promise.reject(sendFails);
    if (call[0] === "POST" && String(call[1]).endsWith("/shares")) {
      return Promise.resolve(shareCreateResponse);
    }
    if (call[0] === "PUT" && putResponse) {
      return Promise.resolve(putResponse);
    }
    return Promise.resolve({});
  },
  apiDownload: () => Promise.resolve(),
  apiGetDownload: () => Promise.resolve(),
  saveBlob: () => {},
}));
mock.module("../useMembersSheet", () => ({
  MembersSheetContext: createContext<unknown>(null),
  useMembersSheet: () => ({ openMembers: () => {} }),
}));

mock.module("react-router-dom", () => ({
  ...require("react-router-dom"),
  useNavigate: () => (to: string) => navigated.push(to),
}));

const { default: ArtifactView, svgImage } = await import("./ArtifactView");

let viewOrigin: string | null = null;

function show(space = "my%20team") {
  const me: Me = {
    person_id: "p1",
    email: "reader@example.com",
    display_name: "Wouter",
    avatar: null,
    view_origin: viewOrigin,
  };
  return render(
    <MeContext.Provider value={{ me, setAvatar: () => {} }}>
      <MemoryRouter initialEntries={[`/s/${space}/artifact/${ID}`]}>
        <Routes>
          <Route path="/s/:space/artifact/:artifact" element={<ArtifactView />} />
        </Routes>
      </MemoryRouter>
    </MeContext.Provider>,
  );
}

beforeEach(() => {
  viewOrigin = null;
  fails = null;
  requested = [];
  sent = [];
  navigated = [];
  sendFails = null;
  versions = [];
  sharesPayload = { shares: [], blocked: false, may_share: false };
  shareCreateResponse = {};
  putResponse = null;
  folderSpaces = [];
  artifact = {
    space: "my team",
    artifact: ID,
    artifact_kind: "html",
    title: "Monthly costs",
    description: "Rent and food",
    source: "<script>window.ran = true</script><b>rent</b>",
    version: 3,
    updated_at: "2026-12-24T07:08:29.370288",
  };
});
afterEach(cleanup);

test("shows title, description and the source as plain text", async () => {
  const { container } = show();
  expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Monthly costs");
  expect(requested).toContain(`/api/artifacts/my%20team/${ID}`);
  expect(screen.getByText("Rent and food")).toBeTruthy();
  expect(container.querySelector("pre")!.textContent).toBe(artifact.source as string);
  expect(container.querySelector("pre script, pre b")).toBeNull();
  expect((window as unknown as { ran?: boolean }).ran).toBeUndefined();
  expect(container.textContent).toContain("v3");
});

test("links to the engrams it is based on and those that link to it", async () => {
  artifact.linked_from = [{ space: "my team", path: "notes/a.md", title: "Budget" }];
  artifact.based_on = [
    { path: "rent.md", title: "Rent", version_used: 1, state: "changed" },
    { version_used: 2, state: "deleted" },
  ];
  show();
  const from = await screen.findByRole("link", { name: "Budget" });
  expect(from.getAttribute("href")).toBe("/s/my%20team/engram/notes/a.md");
  const source = screen.getByRole("link", { name: "Rent" });
  expect(source.getAttribute("href")).toBe("/s/my%20team/engram/rent.md");
  expect(source.parentElement!.textContent).toBe("Rent (changed since)");
  expect(screen.getByText("A deleted engram")).toBeTruthy();
});

test("a deleted artifact says so in words", async () => {
  fails = new FakeApiError("not_found");
  show();
  expect(await screen.findByText(/no artifact here/)).toBeTruthy();
});

test("web pages, diagrams and interactive components have no preview when view_origin is null", async () => {
  for (const kind of ["html", "mermaid", "react"]) {
    artifact.artifact_kind = kind;
    const { container } = show();
    expect(await screen.findByText(/Reef cannot show/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Preview" })).toBeNull();
    expect(container.querySelector("iframe, img")).toBeNull();
    cleanup();
  }
});

test("with view_origin set, html, mermaid and react open in the locked viewer frame", async () => {
  viewOrigin = "https://view.reefwith.me";
  for (const [kind, label] of [
    ["html", "Web page"],
    ["mermaid", "Diagram"],
    ["react", "Interactive"],
  ] as const) {
    artifact.artifact_kind = kind;
    const { container } = show();
    expect(await screen.findByRole("button", { name: "Preview" })).toBeTruthy();
    expect(container.textContent).toContain(label);
    const iframe = container.querySelector("iframe")!;
    expect(iframe.getAttribute("src")).toBe("https://view.reefwith.me/frame");
    expect(iframe.getAttribute("sandbox")).toBe("allow-scripts allow-forms");
    cleanup();
  }
});

test("full-window mode opens for previews and closes via button or Escape", async () => {
  viewOrigin = "https://view.reefwith.me";
  artifact.artifact_kind = "html";
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Full window" }));
  expect(screen.getByRole("dialog", { name: "Monthly costs" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Full window" }));
  expect(screen.getByRole("dialog", { name: "Monthly costs" })).toBeTruthy();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("an SVG is an image, never part of the page", async () => {
  artifact.artifact_kind = "svg";
  artifact.source = "<svg viewBox='0 0 1 1'><script>window.ran = true</script></svg>";
  const { container } = show();
  const image = await screen.findByRole("img", { name: "Rent and food" });
  const [kind, body] = image.getAttribute("src")!.split(",");
  expect(kind).toBe("data:image/svg+xml;charset=utf-8");
  expect(decodeURIComponent(body!)).toBe(
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox='0 0 1 1'><script>window.ran = true</script></svg>`,
  );
  expect(container.querySelector(".artifact-image svg, script")).toBeNull();
  fireEvent.error(image);
  expect(screen.getByText(/cannot be shown/)).toBeTruthy();
});

test("an SVG that names its namespace is left as it is", () => {
  for (const source of [
    '<svg width="1" xmlns="http://www.w3.org/2000/svg"/>',
    '<svg aria-label="a > b" xmlns = "http://www.w3.org/2000/svg"/>',
    '<s:svg xmlns:s="http://www.w3.org/2000/svg"/>',
  ]) {
    expect(decodeURIComponent(svgImage(source).slice(svgImage(source).indexOf(",") + 1))).toBe(source);
  }
});

test("a document is rendered without its scripts", async () => {
  artifact.artifact_kind = "markdown";
  artifact.source = "# Plan\n\n<img src=x onerror=alert(1)><script>window.ran = true</script>";
  const { container } = show();
  expect(await screen.findByRole("heading", { name: "Plan" })).toBeTruthy();
  expect(container.querySelector("script, [onerror]")).toBeNull();
});

test("history goes back to an earlier version and shows the result", async () => {
  versions = [
    { number: 3, message: "Rent to 900", author: "Bob", created_at: "2026-12-24T07:08:29" },
    { number: 2, message: "Kept", author: null, created_at: "2026-12-23T07:08:29" },
  ];
  show();
  fireEvent.click(await screen.findByRole("button", { name: "History" }));
  expect(await screen.findByText("Version 3 (current)")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Go back to 3" })).toBeNull();
  artifact = { ...artifact, version: 4 };
  fireEvent.click(screen.getByRole("button", { name: "Go back to 2" }));
  await waitFor(() => expect(document.body.textContent).toContain("v4"));
  expect(sent).toEqual([["POST", `/api/artifacts/my%20team/${ID}/restore`, { version: 2 }]]);
});

test("deleting asks first and then returns to its space", async () => {
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Delete this artifact…" }));
  expect(sent).toEqual([]);
  // Folders count artifacts, so whoever shows them has to hear of this.
  let told = 0;
  const hear = () => (told += 1);
  window.addEventListener("reef:folders-changed", hear);
  fireEvent.click(screen.getByRole("button", { name: "Delete permanently" }));
  await waitFor(() => expect(navigated).toEqual(["/s/my%20team"]));
  window.removeEventListener("reef:folders-changed", hear);
  expect(told).toBe(1);
  expect(sent).toEqual([["DELETE", `/api/artifacts/my%20team/${ID}`]]);
});

test("the namespace goes on the root, not in a comment before it", () => {
  const address = svgImage("<!-- an <svg > here --><svg width='1'/>");
  expect(decodeURIComponent(address.slice(address.indexOf(",") + 1))).toBe(
    `<!-- an <svg > here --><svg xmlns="http://www.w3.org/2000/svg" width='1'/>`,
  );
});

test("a document fetches nothing from another site", async () => {
  artifact.artifact_kind = "markdown";
  artifact.source =
    "![who <b>](https://elsewhere.example/p.png?id=bob) ![](//elsewhere.example/q.png) ![own](attachments/a.png)";
  const { container } = show();
  const link = await screen.findByRole("link", { name: "Image: who <b>" });
  expect(link.getAttribute("href")).toBe("https://elsewhere.example/p.png?id=bob");
  const images = [...container.querySelectorAll("img")].map((image) => image.getAttribute("src"));
  expect(images).toEqual(["/api/images/my%20team/attachments/a.png"]);
});

test("history notices a version saved elsewhere since the page opened", async () => {
  versions = [
    { number: 4, message: "Elsewhere", author: "Bob", created_at: "2026-12-24T08:08:29" },
    { number: 3, message: "Kept", author: null, created_at: "2026-12-23T07:08:29" },
  ];
  show();
  const history = await screen.findByRole("button", { name: "History" });
  artifact = { ...artifact, version: 4 };
  fireEvent.click(history);
  expect(await screen.findByText("Version 4 (current)")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Go back to 4" })).toBeNull();
  expect(screen.getByRole("button", { name: "Go back to 3" })).toBeTruthy();
  await waitFor(() => expect(document.body.textContent).toContain("v4"));
});

test("a refused change says why and keeps the page", async () => {
  versions = [
    { number: 3, message: "Rent", author: null, created_at: "2026-12-24T07:08:29" },
    { number: 2, message: "Kept", author: null, created_at: "2026-12-23T07:08:29" },
  ];
  sendFails = new FakeApiError("read_only", "You can read this space, but not change it.");
  show();
  fireEvent.click(await screen.findByRole("button", { name: "History" }));
  fireEvent.click(await screen.findByRole("button", { name: "Go back to 2" }));
  expect(await screen.findByText("You can read this space, but not change it.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Delete this artifact…" }));
  fireEvent.click(screen.getByRole("button", { name: "Delete permanently" }));
  await waitFor(() => expect(document.querySelectorAll(".notice").length).toBe(2));
  expect(navigated).toEqual([]);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Monthly costs");
});

test("writers can create link and email shares (including comment with name disclosure) and stop active ones", async () => {
  sharesPayload = {
    shares: [
      {
        id: "s1",
        email: null,
        level: "view",
        version: 3,
        expires_at: null,
        created_at: "2026-12-24T08:00:00Z",
        created_by_name: "Wouter",
        stopped_at: null,
      },
    ],
    blocked: false,
    may_share: true,
  };
  shareCreateResponse = {
    id: "s2",
    email: null,
    level: "view",
    version: null,
    expires_at: null,
    created_at: "2026-12-24T09:00:00Z",
    created_by_name: "Wouter",
    stopped_at: null,
    url: "https://reefwith.me/a#secret-token",
  };
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Share" }));
  fireEvent.click(screen.getByRole("button", { name: "Create link" }));
  expect(await screen.findByText(/cannot be shown again/)).toBeTruthy();
  expect(screen.getByText("https://reefwith.me/a#secret-token")).toBeTruthy();
  expect(sent[0]).toEqual([
    "POST",
    `/api/artifacts/my%20team/${ID}/shares`,
    { email: null, level: "view", version: null, expires_at: null },
  ]);

  // Switch to e-mail: View, Comment, and Edit are offered; Comment and Edit disclose comment author names, and Edit locks version to latest.
  fireEvent.click(screen.getByLabelText("One e-mail address"));
  fireEvent.click(screen.getByLabelText("Comment"));
  expect(screen.getByText("This person will see the names of people who comment.")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("E-mail address"), {
    target: { value: "ada@example.com" },
  });
  fireEvent.click(screen.getByLabelText("Edit"));
  expect(screen.getByText("This person will see the names of people who comment.")).toBeTruthy();
  expect(screen.getByText(/Edit always follows the latest version/)).toBeTruthy();
  shareCreateResponse = {
    id: "s3",
    email: "ada@example.com",
    level: "edit",
    version: null,
    expires_at: null,
    created_at: "2026-12-24T09:01:00Z",
    created_by_name: "Wouter",
    stopped_at: null,
  };
  fireEvent.click(screen.getAllByRole("button", { name: "Share" })[1]!);
  expect(await screen.findByText(/Reef sends no e-mail/)).toBeTruthy();
  expect(sent[1]).toEqual([
    "POST",
    `/api/artifacts/my%20team/${ID}/shares`,
    { email: "ada@example.com", level: "edit", version: null, expires_at: null },
  ]);

  // Stop an existing share.
  fireEvent.click(screen.getByRole("button", { name: "Stop" }));
  await waitFor(() => expect(sent[2]).toEqual(["DELETE", "/api/shares/s1"]));
});

test("non-writing members see the share list only, and blocked artifacts say so", async () => {
  sharesPayload = {
    shares: [
      {
        id: "s1",
        email: "bob@example.com",
        level: "comment",
        version: null,
        expires_at: null,
        created_at: "2026-12-24T08:00:00Z",
        created_by_name: "Wouter",
        stopped_at: null,
      },
    ],
    blocked: true,
    may_share: false,
  };
  show();
  expect(await screen.findByText("Sharing is blocked for this artifact.")).toBeTruthy();
  expect(screen.getByText("bob@example.com")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Share" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
});

test("ended and stopped shares sit in a closed Earlier shares section, and stopping or closing hides a new link", async () => {
  const newLink = {
    id: "s-new",
    email: null,
    level: "view",
    version: null,
    expires_at: null,
    created_at: "2026-12-24T12:00:00Z",
    created_by_name: "Wouter",
    stopped_at: null,
  };
  sharesPayload = {
    shares: [
      {
        id: "s-ended",
        email: "past@example.com",
        level: "view",
        version: null,
        expires_at: "2020-01-01T00:00:00Z",
        created_at: "2019-12-01T00:00:00Z",
        created_by_name: "Wouter",
        stopped_at: null,
      },
      {
        id: "s-stopped",
        email: "old@example.com",
        level: "edit",
        version: null,
        expires_at: null,
        created_at: "2026-12-20T00:00:00Z",
        created_by_name: "Wouter",
        stopped_at: "2026-12-21T00:00:00Z",
      },
    ],
    blocked: false,
    may_share: true,
  };
  shareCreateResponse = { ...newLink, url: "https://reefwith.me/a#once-only" };

  const { container } = show();
  await screen.findByRole("button", { name: "Share" });
  const details = container.querySelector("details.earlier-shares") as HTMLDetailsElement;
  expect(details).not.toBeNull();
  expect(details.open).toBe(false);
  expect(details.textContent).toContain("Earlier shares (2)");
  expect(details.textContent).toContain("past@example.com (ended)");
  expect(details.textContent).toContain("old@example.com (stopped)");
  expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();

  // Create a new link, then stop it: the one-time link box disappears.
  fireEvent.click(screen.getByRole("button", { name: "Share" }));
  sharesPayload = {
    ...sharesPayload,
    shares: [...(sharesPayload.shares as unknown[]), newLink],
  };
  fireEvent.click(screen.getByRole("button", { name: "Create link" }));
  expect(await screen.findByText("https://reefwith.me/a#once-only")).toBeTruthy();

  fireEvent.click(await screen.findByRole("button", { name: "Stop" }));
  await waitFor(() => expect(screen.queryByText("https://reefwith.me/a#once-only")).toBeNull());

  // Creating another link and closing the form also hides the box.
  fireEvent.click(screen.getByRole("button", { name: "Create link" }));
  expect(await screen.findByText("https://reefwith.me/a#once-only")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  await waitFor(() => expect(screen.queryByText("https://reefwith.me/a#once-only")).toBeNull());
});

test("a second link leaves the first one-time link on screen, and an end date is the end of that day here", async () => {
  const link = {
    email: null,
    level: "view",
    version: null,
    expires_at: null,
    created_at: "2026-12-24T12:00:00+00:00",
    created_by_name: "Wouter",
    stopped_at: null,
  };
  sharesPayload = { shares: [], blocked: false, may_share: true };
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Share" }));
  shareCreateResponse = { ...link, id: "one", url: "https://reefwith.me/a#first" };
  fireEvent.click(screen.getByRole("button", { name: "Create link" }));
  expect(await screen.findByText("https://reefwith.me/a#first")).toBeTruthy();

  fireEvent.click(screen.getByLabelText("Ends on a date"));
  fireEvent.change(screen.getByLabelText("End date"), { target: { value: "2099-12-31" } });
  const end = new Date(2099, 11, 31, 23, 59, 59).toISOString();
  const ending = { ...link, id: "two", expires_at: end };
  sharesPayload = { ...sharesPayload, shares: [ending] };
  shareCreateResponse = { ...ending, url: "https://reefwith.me/a#second" };
  fireEvent.click(screen.getByRole("button", { name: "Create link" }));
  expect(await screen.findByText("https://reefwith.me/a#second")).toBeTruthy();
  expect(screen.getByText("https://reefwith.me/a#first")).toBeTruthy();
  expect((sent[1]![2] as { expires_at: string }).expires_at).toBe(end);
  expect(await screen.findByText(/Ends 2099-12-31/)).toBeTruthy();
});

test("slides render one at a time with Previous/Next, keyboard arrows, and no scripts", async () => {
  artifact.artifact_kind = "slides";
  artifact.source = "# Slide One\n\n<script>window.ran = true</script>\n---\n# Slide Two\n\nSecond body";
  const { container } = show();
  expect(await screen.findByRole("heading", { name: "Slide One" })).toBeTruthy();
  expect(screen.getByText("Slide 1 of 2")).toBeTruthy();
  expect(container.querySelector("script")).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(await screen.findByRole("heading", { name: "Slide Two" })).toBeTruthy();
  expect(screen.getByText("Slide 2 of 2")).toBeTruthy();

  fireEvent.keyDown(window, { key: "ArrowLeft" });
  expect(await screen.findByRole("heading", { name: "Slide One" })).toBeTruthy();
});

test("sheets show column letters, row numbers, evaluated formulas, and keep HTML cells inert", async () => {
  artifact.artifact_kind = "sheet";
  artifact.source = 'Item,Cost,Safe\nRent,100,<script>window.ran = true</script>\nTotal,=B2*12,<img src=x onerror=alert(1)>';
  const { container } = show();
  expect(await screen.findByText("1200")).toBeTruthy();
  expect(screen.getByText("A")).toBeTruthy();
  expect(screen.getByText("B")).toBeTruthy();
  expect(screen.getByText("C")).toBeTruthy();
  expect(screen.getByText("<script>window.ran = true</script>")).toBeTruthy();
  expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeTruthy();
  expect(container.querySelector("script, img[onerror]")).toBeNull();
});

test("writers edit and save via PUT /api/artifacts with expected_version, draft survives tabs, and 409 preserves text", async () => {
  sharesPayload = { shares: [], blocked: false, may_share: true };
  artifact.artifact_kind = "markdown";
  artifact.source = "# Draft";
  show();

  fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
  const textarea = screen.getByLabelText("Source") as HTMLTextAreaElement;
  fireEvent.change(textarea, { target: { value: "# Updated draft" } });

  // Draft survives switching tabs and shows disclosure on preview.
  fireEvent.click(screen.getByRole("button", { name: "Preview" }));
  expect(screen.getByText(/Your changes are not saved yet/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  expect(textarea.value).toBe("# Updated draft");

  // 409 preserves text and shows every differing field.
  sendFails = new FakeApiError("version_conflict", "stale", 409);
  artifact = {
    ...artifact,
    version: 4,
    title: "Changed title",
    description: "Changed description",
    source: "# Someone else",
  };
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Someone saved version 4");
  expect(alert.textContent).toContain("Latest title: Changed title");
  expect(alert.textContent).toContain("Latest description: Changed description");
  expect(alert.textContent).toContain("# Someone else");
  expect(textarea.value).toBe("# Updated draft");

  // Saving again sends expected_version 4 and succeeds.
  sendFails = null;
  putResponse = {
    title: "Monthly costs",
    description: "Rent and food",
    kind: "markdown",
    source: "# Updated draft",
    version: 5,
    created_at: "2026-12-24T09:00:00Z",
  };
  artifact = {
    ...artifact,
    title: "Monthly costs",
    description: "Rent and food",
    source: "# Updated draft",
    version: 5,
  };
  fireEvent.click(screen.getByRole("button", { name: "Save my version" }));
  expect(await screen.findByText("Saved version 5.")).toBeTruthy();
  expect(sent[1]).toEqual([
    "PUT",
    `/api/artifacts/my%20team/${ID}`,
    {
      expected_version: 4,
      title: "Monthly costs",
      description: "Rent and food",
      source: "# Updated draft",
    },
  ]);
});

test("sheet grid editor shows results at rest, formulas on focus, supports add/remove/paste, and saves raw formulas", async () => {
  sharesPayload = { shares: [], blocked: false, may_share: true };
  artifact.artifact_kind = "sheet";
  artifact.source = "Item,Amount\nRent,100\nYear,=B2*12";
  show();

  fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
  const b3 = screen.getByLabelText("Cell B3") as HTMLInputElement;
  expect(b3.value).toBe("1200");
  fireEvent.focus(b3);
  expect(b3.value).toBe("=B2*12");
  fireEvent.blur(b3);
  expect(b3.value).toBe("1200");

  // Paste a 2x2 block into A2.
  const a2 = screen.getByLabelText("Cell A2") as HTMLInputElement;
  fireEvent.paste(a2, {
    clipboardData: {
      getData: () => "Food\t50\nGas\t=B2*2",
    },
  });
  expect((screen.getByLabelText("Cell B3") as HTMLInputElement).value).toBe("100");

  // Add a row and a column.
  fireEvent.click(screen.getByRole("button", { name: "Add row" }));
  expect(screen.getByLabelText("Cell A4")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Add column" }));
  expect(screen.getByLabelText("Cell C1")).toBeTruthy();

  // Saving sends raw formulas, never computed results.
  putResponse = {
    title: "Monthly costs",
    description: "Rent and food",
    kind: "sheet",
    source: "Item,Amount,\nFood,50,\nGas,=B2*2,\n,,",
    version: 4,
    created_at: "2026-12-24T09:05:00Z",
  };
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(screen.getByText("Saved version 4.")).toBeTruthy());
  const savedBody = sent[0]![2] as { source: string };
  expect(savedBody.source).toContain("=B2*2");
  expect(savedBody.source).not.toContain("100");
});

test("may_write enables Edit and commenting even when sharing is blocked; viewers see comments read-only", async () => {
  sharesPayload = { shares: [], blocked: true, may_share: false, may_write: true };
  show();
  expect(await screen.findByText("Sharing is blocked for this artifact.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Share" })).toBeNull();
  expect(screen.getByRole("button", { name: "Edit" })).toBeTruthy();
  expect(screen.getByLabelText("Add a comment")).toBeTruthy();
  cleanup();

  sharesPayload = { shares: [], blocked: false, may_share: false, may_write: false };
  show();
  await screen.findByRole("heading", { name: "Comments" });
  expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
  expect(screen.queryByLabelText("Add a comment")).toBeNull();
});

test("Point 3: typing into the editor while Save is in flight keeps the new text and stays unsaved", async () => {
  sharesPayload = { shares: [], blocked: false, may_share: true, may_write: true };
  artifact.artifact_kind = "markdown";
  artifact.source = "# Start";
  let resolvePut!: (val: Record<string, unknown>) => void;
  putResponse = new Promise((resolve) => {
    resolvePut = resolve;
  }) as unknown as Record<string, unknown>;

  show();
  fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
  const textarea = screen.getByLabelText("Source") as HTMLTextAreaElement;
  fireEvent.change(textarea, { target: { value: "# First edit" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  // Keep typing while the PUT is still in flight.
  fireEvent.change(textarea, { target: { value: "# First edit + more" } });
  resolvePut({
    title: "Monthly costs",
    description: "Rent and food",
    kind: "markdown",
    source: "# First edit",
    version: 4,
    created_at: "2026-12-24T09:10:00Z",
  });

  expect(await screen.findByText("Saved version 4.")).toBeTruthy();
  expect(textarea.value).toBe("# First edit + more");
  // Still unsaved: switching to Preview shows the unsaved disclosure.
  fireEvent.click(screen.getByRole("button", { name: "Preview" }));
  expect(screen.getByText(/Your changes are not saved yet/)).toBeTruthy();
});

test("Escape pressed the moment a new link appears does not throw it away", async () => {
  sharesPayload = { shares: [], blocked: false, may_share: true };
  shareCreateResponse = {
    id: "s2", email: null, level: "view", version: null, expires_at: null, stopped_at: null,
    created_at: "2026-12-24T09:00:00Z", created_by_name: "Wouter", url: "https://reefwith.me/a#once",
  };
  const { container } = show();
  fireEvent.click(await screen.findByRole("button", { name: "Share" }));
  // A MutationObserver hears of the link before the browser does anything else.
  let pressed = false;
  const watcher = new MutationObserver(() => {
    if (pressed || !container.querySelector(".share-created")) return;
    pressed = true;
    document.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  });
  watcher.observe(container, { childList: true, subtree: true });
  fireEvent.click(screen.getByRole("button", { name: "Create link" }));
  await waitFor(() => expect(pressed).toBe(true));
  await new Promise((resolve) => setTimeout(resolve, 20));
  watcher.disconnect();
  expect(screen.getByText("https://reefwith.me/a#once")).toBeTruthy();
});

test("Stage 5: consent question appears before the frame mounts; Allow and Show without saving work", async () => {
  viewOrigin = "https://view.reefwith.me";
  artifact.artifact_kind = "html";
  artifact.data = { consent: "ask", may_write_shared: true, authors: ["Alice"] };
  const { container } = show();

  expect(
    await screen.findByText(
      "This artifact can remember what you enter. It was made or changed by Alice. In Chrome and Safari, a dishonest maker could receive what you enter. Allow it?",
    ),
  ).toBeTruthy();
  // Frame must NOT exist before the reader answers the question.
  expect(container.querySelector("iframe")).toBeNull();
  // Erase my data is still reachable without granting consent.
  expect(screen.getByRole("button", { name: "Erase my data" })).toBeTruthy();

  // Choosing "Show without saving" mounts /frame/data without calling consent API, and shows the exact notice.
  fireEvent.click(screen.getByRole("button", { name: "Show without saving" }));
  expect(screen.getByText("Nothing is saved. Do not enter anything private.")).toBeTruthy();
  expect(container.querySelector("iframe")?.getAttribute("src")).toBe(
    "https://view.reefwith.me/frame/data",
  );
  expect(sent).toEqual([]);

  // Clicking "Allow saving" sends PUT .../data/consent with version, then Stop allowing sends DELETE .../data/consent.
  artifact = {
    ...artifact,
    data: { consent: "allowed", may_write_shared: true, authors: [] },
  };
  fireEvent.click(screen.getByRole("button", { name: "Allow saving" }));
  await waitFor(() =>
    expect(sent[0]).toEqual([
      "PUT",
      `/api/artifacts/my%20team/${ID}/data/consent`,
      { version: 3 },
    ]),
  );
  expect(await screen.findByRole("button", { name: "Stop allowing" })).toBeTruthy();

  artifact = {
    ...artifact,
    data: { consent: "ask", may_write_shared: true, authors: ["Alice"] },
  };
  fireEvent.click(screen.getByRole("button", { name: "Stop allowing" }));
  await waitFor(() =>
    expect(sent[1]).toEqual(["DELETE", `/api/artifacts/my%20team/${ID}/data/consent`]),
  );
  // Taking consent back unmounts the frame and asks again.
  await waitFor(() => expect(container.querySelector("iframe")).toBeNull());
  expect(
    screen.getByText(/It was made or changed by Alice\./),
  ).toBeTruthy();
});

test("Stage 5: allowing saving starts the artifact again, however fast the answer comes", async () => {
  viewOrigin = "https://view.reefwith.me";
  artifact.artifact_kind = "html";
  artifact.data = { consent: "ask", may_write_shared: true, authors: ["Alice"] };
  const { container } = show();
  fireEvent.click(await screen.findByRole("button", { name: "Show without saving" }));
  const refused = container.querySelector("iframe")!;
  artifact = { ...artifact, data: { consent: "allowed", may_write_shared: true, authors: [] } };
  // Inside one `act`, everything up to the new answer is drawn in one go, so
  // the question never comes back in between.
  await act(async () => {
    screen.getByRole("button", { name: "Allow saving" }).click();
    await new Promise((resolve) => setTimeout(resolve, 20));
  });
  expect(screen.getByRole("button", { name: "Stop allowing" })).toBeTruthy();
  // The old frame was told "nothing is saved" and would not ask again.
  expect(container.querySelector("iframe")).not.toBeNull();
  expect(container.contains(refused)).toBe(false);
});

test("Stage 5: share form offers Contribute, Show saved shared data, and named shared-data disclosures only when keeps_data is true", async () => {
  viewOrigin = "https://view.reefwith.me";
  sharesPayload = { shares: [], blocked: false, may_share: true, may_write: true };
  artifact.artifact_kind = "html";
  artifact.data = null;

  show();
  fireEvent.click(await screen.findByRole("button", { name: "Share" }));
  expect(screen.queryByLabelText("Show saved shared data")).toBeNull();
  fireEvent.click(screen.getByLabelText("One e-mail address"));
  expect(screen.queryByLabelText("Contribute")).toBeNull();
  expect(screen.queryByText(/saved shared data/)).toBeNull();
  cleanup();

  artifact.data = { consent: "own", may_write_shared: true, authors: [] };
  shareCreateResponse = {
    id: "s-data-link",
    email: null,
    level: "view",
    version: null,
    expires_at: null,
    created_at: "2026-12-24T12:00:00Z",
    created_by_name: "Wouter",
    stopped_at: null,
    shows_data: true,
    url: "https://reefwith.me/a#tok-data",
  };
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Share" }));
  const showDataCheckbox = screen.getByLabelText("Show saved shared data") as HTMLInputElement;
  expect(showDataCheckbox.checked).toBe(false);
  fireEvent.click(showDataCheckbox);
  fireEvent.click(screen.getByRole("button", { name: "Create link" }));
  await waitFor(() =>
    expect(sent[0]).toEqual([
      "POST",
      `/api/artifacts/my%20team/${ID}/shares`,
      { email: null, level: "view", version: null, expires_at: null, shows_data: true },
    ]),
  );

  // Switch to e-mail: View/Comment disclose reading shared data; Contribute/Edit disclose reading and changing it.
  fireEvent.click(screen.getByLabelText("One e-mail address"));
  expect(screen.getByText(/can read the saved shared data/i)).toBeTruthy();
  fireEvent.click(screen.getByLabelText("Edit"));
  expect(screen.getByText(/can read and change the saved shared data/i)).toBeTruthy();
  fireEvent.click(screen.getByLabelText("Contribute"));
  expect(screen.getByText(/will see the names of people who comment/)).toBeTruthy();
  expect(screen.getByText(/can read and change the saved shared data/i)).toBeTruthy();
  expect(screen.getByText(/Contribute always follows the latest version/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("E-mail address"), {
    target: { value: "sam@example.com" },
  });
  shareCreateResponse = {
    id: "s-contrib",
    email: "sam@example.com",
    level: "contribute",
    version: null,
    expires_at: null,
    created_at: "2026-12-24T12:01:00Z",
    created_by_name: "Wouter",
    stopped_at: null,
  };
  fireEvent.click(screen.getAllByRole("button", { name: "Share" })[1]!);
  await waitFor(() =>
    expect(sent[1]).toEqual([
      "POST",
      `/api/artifacts/my%20team/${ID}/shares`,
      { email: "sam@example.com", level: "contribute", version: null, expires_at: null },
    ]),
  );
});

test("Stage 5: editor draft preview for keeps_data artifact runs without saved data and says so", async () => {
  viewOrigin = "https://view.reefwith.me";
  sharesPayload = { shares: [], blocked: false, may_share: true, may_write: true };
  artifact.artifact_kind = "html";
  artifact.data = { consent: "own", may_write_shared: true, authors: [] };

  const { container } = show();
  fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
  fireEvent.click(screen.getByRole("button", { name: "Preview draft" }));
  expect(screen.getByText("This preview runs without saved data.")).toBeTruthy();
  const frames = container.querySelectorAll("iframe");
  expect(frames.length).toBe(1);
  expect(frames[0]!.getAttribute("src")).toBe("https://view.reefwith.me/frame/data");
});

test("Stage 5 review fixes: 409 conflict asks consent for new author, off shows controls only, Allow 409 reloads", async () => {
  viewOrigin = "https://view.reefwith.me";
  sharesPayload = { shares: [], blocked: false, may_share: true, may_write: true };
  artifact.artifact_kind = "html";
  artifact.version = 3;
  artifact.data = { consent: "own", may_write_shared: true, authors: [] };

  const { container } = show();
  await waitFor(() =>
    expect(container.querySelector("iframe")?.getAttribute("src")).toBe(
      "https://view.reefwith.me/frame/data",
    ),
  );

  // Switch to Edit and hit a 409 conflict caused by Bob saving v4.
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  fireEvent.change(screen.getByLabelText("Source"), { target: { value: "<p>Mine</p>" } });
  sendFails = new FakeApiError("version_conflict", "stale", 409);
  artifact = {
    ...artifact,
    version: 4,
    source: "<p>Bob's version</p>",
    data: { consent: "ask", may_write_shared: true, authors: ["Bob"] },
  };
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText(/Someone saved version 4/)).toBeTruthy();

  // Switch to Preview: Bob's v4 must NOT run in a frame; it must ask about Bob!
  fireEvent.click(screen.getByRole("button", { name: "Preview" }));
  expect(container.querySelector("iframe")).toBeNull();
  expect(
    await screen.findByText(/It was made or changed by Bob\./),
  ).toBeTruthy();

  // Clicking Allow while v5 by Carol just arrived returns 409 -> reloads and asks about Carol!
  sendFails = new FakeApiError("version_conflict", "stale", 409);
  artifact = {
    ...artifact,
    version: 5,
    source: "<p>Carol's version</p>",
    data: { consent: "ask", may_write_shared: true, authors: ["Bob", "Carol"] },
  };
  fireEvent.click(screen.getByRole("button", { name: "Allow" }));
  expect(
    await screen.findByText(/It was made or changed by Bob and Carol\./),
  ).toBeTruthy();
  expect(screen.queryByText(/Could not save your choice right now/)).toBeNull();
  cleanup();

  // State "off": uses /frame (no bridge), shows only controls, share form hides Contribute/shows_data.
  sendFails = null;
  artifact = {
    ...artifact,
    version: 6,
    data: { consent: "off", may_write_shared: true, authors: [] },
  };
  const offView = show();
  expect(await screen.findByText(/This version does not keep data/i)).toBeTruthy();
  expect(offView.container.querySelector("iframe")?.getAttribute("src")).toBe(
    "https://view.reefwith.me/frame",
  );
  expect(screen.getByRole("button", { name: "Erase my data" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Stop allowing" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Share" }));
  expect(screen.queryByLabelText("Show saved shared data")).toBeNull();
});

test("Stage 5: Show without saving counts for one version, so a newer one does not run before the question", async () => {
  viewOrigin = "https://view.reefwith.me";
  artifact.artifact_kind = "html";
  artifact.data = { consent: "ask", may_write_shared: true, authors: ["Alice"] };
  sharesPayload = { shares: [], blocked: false, may_share: true, may_write: true };
  const { container } = show();
  fireEvent.click(await screen.findByRole("button", { name: "Show without saving" }));
  await screen.findByLabelText("Add a comment");
  expect(container.querySelector("iframe")).not.toBeNull();

  let mounted = 0;
  const watcher = new MutationObserver((records) => {
    for (const record of records) {
      for (const node of Array.from(record.addedNodes)) {
        if (node instanceof HTMLElement && (node.matches("iframe") || node.querySelector("iframe"))) {
          mounted += 1;
        }
      }
    }
  });
  watcher.observe(container, { childList: true, subtree: true });
  // A comment is refused because Bob just saved another version; the page loads again.
  sendFails = new FakeApiError("version_conflict", "stale", 409);
  artifact = {
    ...artifact,
    version: 4,
    data: { consent: "ask", may_write_shared: true, authors: ["Alice", "Bob"] },
  };
  fireEvent.change(screen.getByLabelText("Add a comment"), { target: { value: "Nice" } });
  fireEvent.click(screen.getByRole("button", { name: "Comment" }));
  expect(await screen.findByText(/It was made or changed by Alice and Bob\./)).toBeTruthy();
  await new Promise((resolve) => setTimeout(resolve, 20));
  watcher.disconnect();
  expect(mounted).toBe(0);
  expect(container.querySelector("iframe")).toBeNull();
});

test("Stage 5: Allow loads again when the newest version no longer keeps data", async () => {
  viewOrigin = "https://view.reefwith.me";
  artifact.artifact_kind = "html";
  artifact.data = { consent: "ask", may_write_shared: true, authors: ["Alice"] };
  const { container } = show();
  await screen.findByRole("button", { name: "Allow" });
  sendFails = new FakeApiError("not_found", "gone", 404);
  artifact = { ...artifact, version: 4, data: null };
  fireEvent.click(screen.getByRole("button", { name: "Allow" }));
  await waitFor(() =>
    expect(container.querySelector("iframe")?.getAttribute("src")).toBe(
      "https://view.reefwith.me/frame",
    ),
  );
  expect(screen.queryByText(/Could not save your choice/)).toBeNull();
});

function teamFolders(writable: boolean) {
  return [{ space: "my team", writable, folders: [{ id: "rome", name: "Rome", path: "Trips/Rome" }] }];
}

test("a member moves it to a folder of its space, and out of it again", async () => {
  folderSpaces = teamFolders(true);
  show();
  const choice = (await screen.findByLabelText("Folder")) as HTMLSelectElement;
  expect(choice.value).toBe("");
  fireEvent.change(choice, { target: { value: "Trips/Rome" } });
  await waitFor(() => expect(choice.value).toBe("Trips/Rome"));
  expect(sent).toEqual([["POST", "/api/artifacts/move", { artifacts: [ID], folder_id: "rome" }]]);
  await waitFor(() => expect(choice.disabled).toBe(false));
  fireEvent.change(choice, { target: { value: "" } });
  await waitFor(() => expect(choice.value).toBe(""));
  expect(sent[1]).toEqual(["POST", "/api/artifacts/move", { artifacts: [ID], folder_id: null }]);
});

test("a refused move says so and keeps the folder", async () => {
  folderSpaces = teamFolders(true);
  artifact.folder = "Trips/Rome";
  sendFails = new Error("That folder is gone.");
  show();
  const choice = (await screen.findByLabelText("Folder")) as HTMLSelectElement;
  fireEvent.change(choice, { target: { value: "" } });
  expect((await screen.findByRole("alert")).textContent).toBe("That folder is gone.");
  expect(choice.value).toBe("Trips/Rome");
});

test("a viewer reads the folder and cannot change it", async () => {
  folderSpaces = teamFolders(false);
  artifact.folder = "Trips/Rome";
  show();
  expect(await screen.findByText("Folder: Trips/Rome")).toBeTruthy();
  expect(screen.queryByLabelText("Folder")).toBeNull();
});
