/** Signed-in view of an artifact shared with you: preview, source, edit + 409, report. */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import type { Me } from "../types";
import { MeContext } from "../useMe";
import { wholeApi } from "../testApi";

class FakeApiError extends Error {
  status: number;
  code: string;
  detail?: string;
  constructor(status: number, code: string, detail?: string) {
    super(detail || code);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

let sharedArtifact: Record<string, unknown> = {};
let getFails: Error | null = null;
let sendFails: Error | null = null;
let sendResult: Record<string, unknown> = {};
let sent: unknown[][] = [];
let fetched: string[] = [];

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: FakeApiError,
  apiGet: (path: string) => {
    fetched.push(path);
    if (path.includes("/comments")) {
      return Promise.resolve({ comments: [], next: null, remaining: 0 });
    }
    return getFails ? Promise.reject(getFails) : Promise.resolve(sharedArtifact);
  },
  apiSend: (...call: unknown[]) => {
    sent.push(call);
    return sendFails ? Promise.reject(sendFails) : Promise.resolve(sendResult);
  },
  apiDownload: () => Promise.resolve(),
  apiGetDownload: () => Promise.resolve(),
  saveBlob: () => {},
}));

const { default: SharedArtifactView } = await import("./SharedArtifactView");

function show(viewOrigin: string | null = "https://view.reefwith.me") {
  const me: Me = {
    person_id: "p1",
    email: "ada@example.com",
    display_name: "Ada",
    avatar: null,
    view_origin: viewOrigin,
  };
  return render(
    <MeContext.Provider value={{ me, setAvatar: () => {} }}>
      <MemoryRouter initialEntries={["/shared/sh-1"]}>
        <Routes>
          <Route path="/shared/:shareId" element={<SharedArtifactView />} />
        </Routes>
      </MemoryRouter>
    </MeContext.Provider>,
  );
}

beforeEach(() => {
  getFails = null;
  sendFails = null;
  sent = [];
  fetched = [];
  sharedArtifact = {
    share_id: "sh-1",
    title: "Budget",
    description: "Monthly numbers",
    kind: "markdown",
    source: "# Budget\n\nRent: 900",
    version: 2,
    created_at: "2026-12-24T09:00:00Z",
    level: "view",
  };
  sendResult = { ...sharedArtifact, version: 3 };
});

afterEach(cleanup);

test("view share shows preview and source, no edit tab, no history, no comments, and can report", async () => {
  const { container } = show();
  await waitFor(() => expect(container.querySelector("h1.reading-title")?.textContent).toBe("Budget"));
  expect(screen.getByText("Made by somebody who uses Reef. Reef did not check it.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "History" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Comments" })).toBeNull();
  expect(fetched.some((u) => u.includes("/comments"))).toBe(false);

  fireEvent.click(screen.getByRole("button", { name: "Report this page" }));
  fireEvent.click(screen.getByLabelText("Harmful or dangerous content"));
  fireEvent.click(screen.getByRole("button", { name: "Send report" }));
  expect(await screen.findByText(/Your report has been sent/)).toBeTruthy();
  expect(sent).toEqual([["POST", "/api/shared/sh-1/report", { reason: "harmful" }]]);
});

test("edit share sends expected_version and preserves the person's text on 409", async () => {
  sharedArtifact.level = "edit";
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
  const textarea = screen.getByLabelText("Source") as HTMLTextAreaElement;
  fireEvent.change(textarea, { target: { value: "# Budget\n\nRent: 950" } });

  // Simulate a 409 conflict while someone else saved v3.
  sendFails = new FakeApiError(409, "version_conflict", "stale");
  sharedArtifact = { ...sharedArtifact, version: 3, source: "# Budget\n\nRent: 920" };
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  expect(await screen.findByText(/Someone saved version 3/)).toBeTruthy();
  // The person's draft is never overwritten.
  expect(textarea.value).toBe("# Budget\n\nRent: 950");
  expect(screen.getByText(/Rent: 920/)).toBeTruthy();
  expect(sent[0]).toEqual([
    "PUT",
    "/api/shared/sh-1",
    {
      expected_version: 2,
      title: "Budget",
      description: "Monthly numbers",
      source: "# Budget\n\nRent: 950",
    },
  ]);

  // Saving again sends the advanced expected_version (3) and succeeds.
  sendFails = null;
  sendResult = { ...sharedArtifact, version: 4, source: "# Budget\n\nRent: 950" };
  fireEvent.click(screen.getByRole("button", { name: "Save my version" }));
  await waitFor(() => expect(screen.getByText("Saved version 4.")).toBeTruthy());
  expect(sent[1]).toEqual([
    "PUT",
    "/api/shared/sh-1",
    {
      expected_version: 3,
      title: "Budget",
      description: "Monthly numbers",
      source: "# Budget\n\nRent: 950",
    },
  ]);
});

test("switching tabs keeps what the person typed, and says the preview is the saved version", async () => {
  sharedArtifact.level = "edit";
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
  fireEvent.change(screen.getByLabelText("Source"), { target: { value: "Rent: 950" } });
  fireEvent.click(screen.getByRole("button", { name: "Preview" }));
  expect(screen.getByText(/Your changes are not saved yet/)).toBeTruthy();
  const leaving = new window.Event("beforeunload", { cancelable: true });
  window.dispatchEvent(leaving);
  expect(leaving.defaultPrevented).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  expect((screen.getByLabelText("Source") as HTMLTextAreaElement).value).toBe("Rent: 950");
});

test("a conflict shows a title and description that somebody else changed", async () => {
  sharedArtifact.level = "edit";
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
  fireEvent.change(screen.getByLabelText("Source"), { target: { value: "Rent: 950" } });
  sendFails = new FakeApiError(409, "version_conflict", "stale");
  sharedArtifact = { ...sharedArtifact, version: 3, title: "Budget 2027" };
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  const notice = await screen.findByRole("alert");
  expect(notice.textContent).toContain("Latest title: Budget 2027");
  expect(notice.textContent).not.toContain("Latest description");
});

test("a recipient removes a share after confirming", async () => {
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Remove from my list…" }));
  expect(sent).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Remove" }));
  await waitFor(() => expect(sent).toEqual([["DELETE", "/api/shared/sh-1"]]));
});

test("a fault is not shown as a share that ended", async () => {
  getFails = new FakeApiError(500, "unavailable");
  show();
  expect(await screen.findByText(/Reef could not open this right now/)).toBeTruthy();
  getFails = null;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect((await screen.findAllByRole("heading", { name: "Budget" })).length).toBe(2);
});

test("comment share shows comments without Edit, and draft comment survives switching tabs and warns on leave", async () => {
  sharedArtifact.level = "comment";
  show();
  expect(await screen.findByRole("heading", { name: "Comments" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
  await waitFor(() => expect(fetched).toContain("/api/shared/sh-1/comments"));

  const box = screen.getByLabelText("Add a comment") as HTMLTextAreaElement;
  fireEvent.change(box, { target: { value: "Check rent figure" } });
  fireEvent.click(screen.getByRole("button", { name: "Source" }));
  expect(box.value).toBe("Check rent figure");
  const leaving = new window.Event("beforeunload", { cancelable: true });
  window.dispatchEvent(leaving);
  expect(leaving.defaultPrevented).toBe(true);
});

test("Stage 5: named share consent asks with somebody else, contribute allows commenting, and 409 reloads consent", async () => {
  sharedArtifact = {
    ...sharedArtifact,
    kind: "html",
    source: "<p>Tracker</p>",
    level: "contribute",
    data: { consent: "ask", may_write_shared: true, authors: null },
  };
  const { container } = show();

  expect(
    await screen.findByText(
      "This artifact can remember what you enter. It was made or changed by somebody else. In Chrome and Safari, a dishonest maker could receive what you enter. Allow it?",
    ),
  ).toBeTruthy();
  expect(container.querySelector("iframe")).toBeNull();
  // Contribute can comment, cannot edit.
  expect(screen.getByRole("heading", { name: "Comments" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
  expect(screen.getByRole("button", { name: "Erase shared data" })).toBeTruthy();

  // Allow 409 reloads the new version and keeps asking.
  sendFails = new FakeApiError(409, "version_conflict", "stale");
  sharedArtifact = { ...sharedArtifact, version: 3, data: { consent: "ask", may_write_shared: true, authors: null } };
  fireEvent.click(screen.getByRole("button", { name: "Allow" }));
  await waitFor(() =>
    expect(sent[0]).toEqual(["PUT", "/api/shared/sh-1/data/consent", { version: 2 }]),
  );
  await waitFor(() => expect(container.textContent).toContain("v3"));
  expect(container.querySelector("iframe")).toBeNull();

  // Allow on v3 succeeds.
  sendFails = null;
  sharedArtifact = { ...sharedArtifact, version: 3, data: { consent: "allowed", may_write_shared: true, authors: null } };
  fireEvent.click(screen.getByRole("button", { name: "Allow" }));
  await waitFor(() =>
    expect(sent[1]).toEqual(["PUT", "/api/shared/sh-1/data/consent", { version: 3 }]),
  );
  await waitFor(() =>
    expect(container.querySelector("iframe")?.getAttribute("src")).toBe(
      "https://view.reefwith.me/frame/data",
    ),
  );
  cleanup();

  // Edit share hitting a 409 conflict reloads from the server before showing Preview (never runs new source under old consent).
  sent = [];
  fetched = [];
  sharedArtifact = {
    ...sharedArtifact,
    kind: "html",
    source: "<p>v2</p>",
    version: 2,
    level: "edit",
    data: { consent: "allowed", may_write_shared: true, authors: null },
  };
  const editView = show();
  await waitFor(() =>
    expect(editView.container.querySelector("iframe")?.getAttribute("src")).toBe(
      "https://view.reefwith.me/frame/data",
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  fireEvent.change(screen.getByLabelText("Source"), { target: { value: "<p>my edit</p>" } });
  sendFails = new FakeApiError(409, "version_conflict", "stale");
  sharedArtifact = {
    ...sharedArtifact,
    version: 3,
    source: "<p>someone else</p>",
    data: { consent: "ask", may_write_shared: true, authors: null },
  };
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText(/Someone saved version 3/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Preview" }));
  expect(editView.container.querySelector("iframe")).toBeNull();
  expect(await screen.findByText(/It was made or changed by somebody else\./)).toBeTruthy();
});

test("Stage 5: when loading again fails, the page says so and Allow works later", async () => {
  sharedArtifact = {
    ...sharedArtifact,
    kind: "html",
    source: "<p>Tracker</p>",
    data: { consent: "ask", may_write_shared: false, authors: null },
  };
  const { container } = show();
  await screen.findByRole("button", { name: "Allow" });
  getFails = new Error("offline");
  fireEvent.click(screen.getByRole("button", { name: "Allow" }));
  expect(await screen.findByText(/Reef could not open this right now/)).toBeTruthy();
  expect(container.querySelector("iframe")).toBeNull();

  getFails = null;
  sharedArtifact = {
    ...sharedArtifact,
    data: { consent: "allowed", may_write_shared: false, authors: null },
  };
  fireEvent.click(screen.getByRole("button", { name: "Allow" }));
  await waitFor(() => expect(container.querySelector("iframe")).not.toBeNull());
  expect(screen.queryByText(/Reef could not open this right now/)).toBeNull();
});
