/**
 * Unit tests for `ArtifactComments`: threading, version badge, missing-quote
 * note, resolved folding, cursor pagination, author fallback, XSS text-only
 * rendering, and refusal/fault handling that preserves typed text.
 */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

import type { ArtifactComment, ArtifactCommentsResponse } from "../types";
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

let getHandler: (path: string) => Promise<ArtifactCommentsResponse> = () =>
  Promise.resolve({ comments: [], next: null, remaining: 0 });
let sendHandler: (method: string, path: string, body?: unknown) => Promise<unknown> = () =>
  Promise.resolve({});
let sentCalls: Array<{ method: string; path: string; body?: unknown }> = [];

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: FakeApiError,
  apiGet: (path: string) => getHandler(path),
  apiSend: (method: string, path: string, body?: unknown) => {
    sentCalls.push({ method, path, body });
    return sendHandler(method, path, body);
  },
  apiDownload: () => Promise.resolve(),
  apiGetDownload: () => Promise.resolve(),
  saveBlob: () => {},
}));

const { ArtifactComments } = await import("./ArtifactComments");

function makeComment(overrides: Partial<ArtifactComment> = {}): ArtifactComment {
  return {
    id: "c1",
    thread_id: "c1",
    version: 2,
    text: "Looks good",
    quote: null,
    reply_to: null,
    created_at: "2026-12-24T10:00:00Z",
    resolved_at: null,
    state_changed_at: null,
    is_mine: false,
    from_space: true,
    author_name: "Ada Lovelace",
    ...overrides,
  };
}

beforeEach(() => {
  sentCalls = [];
  getHandler = () => Promise.resolve({ comments: [], next: null, remaining: 0 });
  sendHandler = () => Promise.resolve({});
});

afterEach(cleanup);

test("renders open threads, version tag only when different, missing-quote note, Someone who left, and folded resolved threads", async () => {
  getHandler = () =>
    Promise.resolve({
      comments: [
        makeComment({
          id: "c1",
          thread_id: "c1",
          version: 1,
          quote: "Deleted line",
          text: "<script>window.__xss=1</script>Check this",
          author_name: "<b>Evil</b>",
        }),
        makeComment({
          id: "c2",
          thread_id: "c1",
          version: 1,
          reply_to: "c1",
          text: "Reply from departed member",
          author_name: null,
        }),
        makeComment({
          id: "c3",
          thread_id: "c3",
          version: 2,
          quote: "Current line",
          text: "Already handled",
          resolved_at: "2026-12-24T11:00:00Z",
          author_name: "Bob",
        }),
      ],
      next: null,
      remaining: 0,
    });

  const { container } = render(
    <ArtifactComments
      commentsUrl="/api/artifacts/personal/a1/comments"
      currentVersion={2}
      currentSource="Current line only"
      mayComment={true}
      pendingQuote={null}
      onClearPendingQuote={() => {}}
    />,
  );

  expect(await screen.findByText("On v1")).toBeTruthy();
  expect(screen.getByText("This passage is no longer in this version.")).toBeTruthy();
  expect(screen.getByText("<b>Evil</b>")).toBeTruthy();
  expect(screen.getByText("<script>window.__xss=1</script>Check this")).toBeTruthy();
  expect(screen.getByText("Someone who left")).toBeTruthy();
  expect(container.querySelector("script, .comment-author b")).toBeNull();

  // Resolved thread sits inside a closed details element, and current version (v2) has no "On v2" badge.
  const resolved = container.querySelector("details.resolved-comments") as HTMLDetailsElement;
  expect(resolved).not.toBeNull();
  expect(resolved.open).toBe(false);
  expect(resolved.textContent).toContain("Resolved (1)");
  expect(resolved.textContent).toContain("Already handled");
  expect(resolved.textContent).not.toContain("On v2");
});

test("cursor pagination appends next page and merges replies into existing threads", async () => {
  getHandler = (path) => {
    if (path.includes("after=100")) {
      return Promise.resolve({
        comments: [
          makeComment({
            id: "c2",
            thread_id: "c1",
            reply_to: "c1",
            text: "Page two reply",
            author_name: "Grace",
          }),
        ],
        next: null,
        remaining: 0,
      });
    }
    return Promise.resolve({
      comments: [makeComment({ id: "c1", thread_id: "c1", text: "Page one root" })],
      next: "100",
      remaining: 1,
    });
  };

  render(
    <ArtifactComments
      commentsUrl="/api/artifacts/personal/a1/comments"
      currentVersion={2}
      currentSource="Hello"
      mayComment={false}
      pendingQuote={null}
      onClearPendingQuote={() => {}}
    />,
  );

  expect(await screen.findByText("Page one root")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Load more comments (1 left)" }));
  expect(await screen.findByText("Page two reply")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Load more/ })).toBeNull();
});

test("posts comment with quote, replies, resolves and reopens, and preserves text on 429/404/offline refusals", async () => {
  let cleared = 0;
  let dirtyStates: boolean[] = [];
  getHandler = () => Promise.resolve({ comments: [], next: null, remaining: 0 });
  sendHandler = (_m, path) => {
    if (path.endsWith("/resolve")) {
      return Promise.resolve({ thread_id: "c10", resolved_at: "2026-12-24T12:00:00Z" });
    }
    if (path.endsWith("/reopen")) {
      return Promise.resolve({ thread_id: "c10", resolved_at: null });
    }
    return Promise.resolve(
      makeComment({ id: "c10", thread_id: "c10", quote: "Rent: 900", text: "Check rent" }),
    );
  };

  render(
    <ArtifactComments
      commentsUrl="/api/shared/sh-1/comments"
      currentVersion={2}
      currentSource="Rent: 900"
      mayComment={true}
      isShared={true}
      pendingQuote="Rent: 900"
      onClearPendingQuote={() => {
        cleared += 1;
      }}
      onDirtyChange={(d) => dirtyStates.push(d)}
    />,
  );

  const box = (await screen.findByLabelText("Add a comment")) as HTMLTextAreaElement;
  fireEvent.change(box, { target: { value: "Check rent" } });
  expect(dirtyStates.at(-1)).toBe(true);

  // First simulate 429 rate limit: text stays intact and detail is shown.
  sendHandler = () => Promise.reject(new FakeApiError(429, "rate_limited", "Hourly comment limit reached."));
  fireEvent.click(screen.getByRole("button", { name: "Comment" }));
  expect(await screen.findByText(/Hourly comment limit reached/)).toBeTruthy();
  expect(box.value).toBe("Check rent");
  expect(cleared).toBe(0);

  // Simulate 404 (stopped share): text still stays intact.
  sendHandler = () => Promise.reject(new FakeApiError(404, "not_found"));
  fireEvent.click(screen.getByRole("button", { name: "Comment" }));
  expect(await screen.findByText(/This share is no longer available/)).toBeTruthy();
  expect(box.value).toBe("Check rent");

  // Simulate network/offline fault: text stays intact, NOT called an ended share.
  sendHandler = () => Promise.reject(new TypeError("Failed to fetch"));
  fireEvent.click(screen.getByRole("button", { name: "Comment" }));
  const offlineAlert = await screen.findByRole("alert");
  expect(offlineAlert.textContent).toContain("Check your connection");
  expect(offlineAlert.textContent).not.toContain("stopped");
  expect(box.value).toBe("Check rent");

  // Now succeed.
  sendHandler = (_m, path) => {
    if (path.endsWith("/resolve")) {
      return Promise.resolve({ thread_id: "c10", resolved_at: "2026-12-24T12:00:00Z" });
    }
    if (path.endsWith("/reopen")) {
      return Promise.resolve({ thread_id: "c10", resolved_at: null });
    }
    return Promise.resolve(
      makeComment({ id: "c10", thread_id: "c10", quote: "Rent: 900", text: "Check rent" }),
    );
  };
  fireEvent.click(screen.getByRole("button", { name: "Comment" }));
  expect(await screen.findByText("Check rent")).toBeTruthy();
  expect(box.value).toBe("");
  expect(cleared).toBe(1);

  // Resolve and then reopen the thread.
  fireEvent.click(screen.getByRole("button", { name: "Resolve" }));
  expect(await screen.findByText("Resolved (1)")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Reopen" }));
  await waitFor(() => expect(screen.queryByText("Resolved (1)")).toBeNull());
  expect(sentCalls.map((c) => c.path)).toContain("/api/shared/sh-1/comments/c10/resolve");
  expect(sentCalls.map((c) => c.path)).toContain("/api/shared/sh-1/comments/c10/reopen");
});

test("a load fault offers Try again and is not shown as an ended share", async () => {
  getHandler = () => Promise.reject(new FakeApiError(503, "unavailable"));
  render(
    <ArtifactComments
      commentsUrl="/api/shared/sh-1/comments"
      currentVersion={1}
      currentSource="Hi"
      mayComment={true}
      isShared={true}
      pendingQuote={null}
      onClearPendingQuote={() => {}}
    />,
  );
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Check your connection");
  expect(alert.textContent).not.toContain("stopped");

  getHandler = () => Promise.resolve({ comments: [makeComment({ text: "Recovered" })], next: null, remaining: 0 });
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Recovered")).toBeTruthy();
});

test("Point 3: typing more into a comment or reply while posting removes only the sent part", async () => {
  getHandler = () =>
    Promise.resolve({
      comments: [makeComment({ id: "c1", thread_id: "c1", text: "Root" })],
      next: null,
      remaining: 0,
    });
  let resolvePost!: (val: ArtifactComment) => void;
  sendHandler = () =>
    new Promise<ArtifactComment>((resolve) => {
      resolvePost = resolve;
    });

  render(
    <ArtifactComments
      commentsUrl="/api/artifacts/personal/a1/comments"
      currentVersion={2}
      currentSource="Hi"
      mayComment={true}
      pendingQuote={null}
      onClearPendingQuote={() => {}}
    />,
  );

  const box = (await screen.findByLabelText("Add a comment")) as HTMLTextAreaElement;
  fireEvent.change(box, { target: { value: "First thought" } });
  fireEvent.click(screen.getByRole("button", { name: "Comment" }));
  // User keeps typing while the POST is in flight.
  fireEvent.change(box, { target: { value: "First thought and more" } });
  resolvePost(makeComment({ id: "c2", thread_id: "c2", text: "First thought" }));

  await waitFor(() => expect(screen.getByText("First thought")).toBeTruthy());
  expect(box.value).toBe("and more");

  // Same for a reply in flight.
  fireEvent.click(screen.getAllByRole("button", { name: "Reply" })[0]!);
  const replyBox = screen.getByLabelText(/Reply to/) as HTMLTextAreaElement;
  fireEvent.change(replyBox, { target: { value: "Reply part 1" } });
  fireEvent.click(screen.getByRole("button", { name: "Post reply" }));
  fireEvent.change(replyBox, { target: { value: "Reply part 1 extra" } });
  resolvePost(makeComment({ id: "c3", thread_id: "c1", reply_to: "c1", text: "Reply part 1" }));

  await waitFor(() => expect(screen.getByText("Reply part 1")).toBeTruthy());
  expect(replyBox.value).toBe("extra");
});

test("Point 8: 409 version_conflict on comment reloads latest version, keeps text, and does not say share ended", async () => {
  let reloaded = 0;
  getHandler = () => Promise.resolve({ comments: [], next: null, remaining: 0 });
  sendHandler = () =>
    Promise.reject(
      new FakeApiError(
        409,
        "version_conflict",
        "Someone saved a newer version while you were writing.",
      ),
    );

  render(
    <ArtifactComments
      commentsUrl="/api/shared/sh-1/comments"
      currentVersion={1}
      currentSource="Old"
      mayComment={true}
      isShared={true}
      pendingQuote={null}
      onClearPendingQuote={() => {}}
      onVersionConflict={() => {
        reloaded += 1;
      }}
    />,
  );

  const box = (await screen.findByLabelText("Add a comment")) as HTMLTextAreaElement;
  fireEvent.change(box, { target: { value: "My note" } });
  fireEvent.click(screen.getByRole("button", { name: "Comment" }));
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Someone saved a newer version");
  expect(alert.textContent).not.toContain("stopped");
  expect(box.value).toBe("My note");
  expect(reloaded).toBe(1);
});
