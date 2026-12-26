/** Everything that shows folders shares one answer, and one request for it. */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";

import { wholeApi } from "./testApi";

let asked = 0;
let files = 1;

mock.module("./api", () => ({
  ...wholeApi,
  ApiError: class extends Error {},
  apiGet: () => {
    asked += 1;
    return Promise.resolve({ spaces: [{ space: "trip", total_files: files, folders: [] }] });
  },
}));

const { announceFoldersChanged, useFolders } = await import("./useFolders");

function Count({ name }: { name: string }) {
  return <p>{name} {useFolders(true).spaces[0]?.total_files ?? "none"}</p>;
}

beforeEach(() => {
  asked = 0;
  files = 1;
});
afterEach(cleanup);

test("a place that shows folders later uses the answer that is there", async () => {
  const view = render(<Count name="sidebar" />);
  await screen.findByText("sidebar 1");
  view.rerender(<><Count name="sidebar" /><Count name="page" /></>);
  await screen.findByText("page 1");
  expect(asked).toBe(1);
});

test("a change is asked for once and reaches every place", async () => {
  render(<><Count name="sidebar" /><Count name="page" /></>);
  await screen.findByText("page 1");
  files = 2;
  act(() => announceFoldersChanged());
  await screen.findByText("page 2");
  await screen.findByText("sidebar 2");
  expect(asked).toBe(2);
});

test("an answer that is no longer fresh is asked for again, for every place", async () => {
  const view = render(<Count name="sidebar" />);
  await screen.findByText("sidebar 1");
  files = 3;
  const now = Date.now;
  const later = now() + 60_000;
  Date.now = () => later;
  try {
    view.rerender(<><Count name="sidebar" /><Count name="page" /></>);
    await waitFor(() => expect(asked).toBe(2));
  } finally {
    Date.now = now;
  }
  await screen.findByText("sidebar 3");
});
