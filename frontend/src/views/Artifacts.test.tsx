/** The page with every artifact: search, filter by space, and the empty state. */

import { afterEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { wholeApi } from "../testApi";

let artifacts: Record<string, unknown>[] = [];
let shared: Record<string, unknown>[] = [];

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: class extends Error {},
  apiGet: (path: string) =>
    Promise.resolve(path === "/api/shared" ? { shared } : { artifacts }),
  apiSend: () => Promise.resolve({}),
  apiDownload: () => Promise.resolve(),
}));

const { default: Artifacts } = await import("./Artifacts");

function made(artifact: string, space: string, title: string, artifact_kind = "svg") {
  return {
    artifact, space, title, artifact_kind,
    description: "By day", version: 1, updated_at: "2026-12-24T07:08:29",
  };
}

function show() {
  render(<MemoryRouter><Artifacts /></MemoryRouter>);
}

function titles() {
  return [...document.querySelectorAll(".page-row-title")].map((title) => title.textContent);
}

afterEach(() => {
  shared = [];
  cleanup();
});

test("lists each with a link and what kind it is", async () => {
  artifacts = [made("a1", "my team", "Costs", "html")];
  show();
  const link = await screen.findByRole("link", { name: /Costs/ });
  expect(link.getAttribute("href")).toBe("/s/my%20team/artifact/a1");
  expect(link.textContent).toContain("Web page");
  expect(link.textContent).toContain("my team");
  // One space needs no filter.
  expect(screen.queryByRole("group", { name: "Filter by space" })).toBeNull();
});

test("search and space narrow the list together", async () => {
  artifacts = [made("a", "home", "Costs"), made("b", "trip", "Costs"), made("c", "trip", "Route")];
  show();
  fireEvent.click(await screen.findByRole("button", { name: /^trip/ }));
  expect(titles()).toEqual(["Costs", "Route"]);
  const search = screen.getByRole("searchbox");
  fireEvent.change(search, { target: { value: "day COSTS" } });
  expect(titles()).toEqual(["Costs"]);
  fireEvent.change(search, { target: { value: "nothing" } });
  expect(screen.getByText("No artifact matches this.")).toBeTruthy();
});

test("without artifacts it says how to get one", async () => {
  artifacts = [];
  show();
  expect(await screen.findByText(/keep this in Reef/)).toBeTruthy();
});

test("lists artifacts shared with you without any space name", async () => {
  artifacts = [];
  shared = [
    {
      share_id: "sh-1",
      title: "Team roadmap",
      description: "Q1 milestones",
      kind: "react",
      version: 2,
      created_at: "2026-12-24T07:08:29Z",
      level: "edit",
    },
  ];
  show();
  expect(await screen.findByRole("heading", { name: "Shared with you" })).toBeTruthy();
  const link = screen.getByRole("link", { name: /Team roadmap/ });
  expect(link.getAttribute("href")).toBe("/shared/sh-1");
  expect(link.textContent).toContain("Interactive");
  expect(link.textContent).toContain("Edit");
});
