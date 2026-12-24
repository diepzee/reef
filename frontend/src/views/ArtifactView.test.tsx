/** The page of an artifact: its source is shown as text and never runs. */

import { createContext } from "react";
import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

class FakeApiError extends Error {
  code: string;
  constructor(code: string) {
    super(code);
    this.code = code;
  }
}

const ID = "96b5e839-0810-4f0d-9a8b-022c690728bb";
let artifact: Record<string, unknown> = {};
let fails: Error | null = null;
let requested: string[] = [];

// Every mock of `../api` must present its whole surface; see EngramView.test.tsx.
mock.module("../api", () => ({
  ApiError: FakeApiError,
  apiGet: (path: string) => {
    requested.push(path);
    return fails ? Promise.reject(fails) : Promise.resolve(artifact);
  },
  apiSend: () => Promise.resolve({}),
  apiDownload: () => Promise.resolve(),
}));
mock.module("../useMembersSheet", () => ({
  MembersSheetContext: createContext<unknown>(null),
  useMembersSheet: () => ({ openMembers: () => {} }),
}));

const { default: ArtifactView } = await import("./ArtifactView");

function show(space = "my%20team") {
  return render(
    <MemoryRouter initialEntries={[`/s/${space}/artifact/${ID}`]}>
      <Routes>
        <Route path="/s/:space/artifact/:artifact" element={<ArtifactView />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  fails = null;
  requested = [];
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
  expect(requested).toEqual([`/api/artifacts/my%20team/${ID}`]);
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
