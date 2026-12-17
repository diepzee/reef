/**
 * The offer to join documents stored in parts: shown only when there is
 * something to join, and it follows the worker until the parts are gone.
 */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

let answer = { sets: 0, files: 0, joining: 0, failed: 0 };
let sent: string[] = [];

// A mock of `../api` replaces the module for the whole run, so it carries
// the whole surface.
mock.module("../api", () => ({
  ApiError: class extends Error {},
  apiGet: () => Promise.resolve(answer),
  apiSend: (method: string, path: string) => {
    sent.push(`${method} ${path}`);
    answer = { ...answer, joining: answer.sets };
    return Promise.resolve(answer);
  },
  apiDownload: () => Promise.resolve(),
}));

const { FileParts } = await import("./FileParts");

beforeEach(() => {
  answer = { sets: 0, files: 0, joining: 0, failed: 0 };
  sent = [];
});

afterEach(cleanup);

test("nothing is shown when no document is stored in parts", async () => {
  const { container } = render(<FileParts onJoined={() => undefined} />);
  await new Promise((resolve) => setTimeout(resolve, 10));
  expect(container.textContent).toBe("");
});

test("the offer names the counts, and the button starts the joining", async () => {
  answer = { sets: 12, files: 100, joining: 0, failed: 0 };
  render(<FileParts onJoined={() => undefined} />);
  expect(await screen.findByText(/100 files are parts of 12 documents/)).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "Join the parts" }));
  await waitFor(() => expect(sent).toEqual(["POST /api/files/join"]));
  expect((await screen.findByRole("status")).textContent).toContain("Joining 12 documents");
  expect(screen.queryByRole("button")).toBeNull();
});

test("one document is named in the singular", async () => {
  answer = { sets: 1, files: 4, joining: 1, failed: 0 };
  render(<FileParts onJoined={() => undefined} />);
  expect((await screen.findByRole("status")).textContent).toContain("Joining 1 document.");
});

test("a document that could not be joined is named, and its parts are kept", async () => {
  answer = { sets: 0, files: 0, joining: 0, failed: 2 };
  render(<FileParts onJoined={() => undefined} />);
  expect(await screen.findByText(/2 documents stored in parts could not be joined/)).toBeDefined();
  expect(screen.queryByRole("button")).toBeNull();
});
