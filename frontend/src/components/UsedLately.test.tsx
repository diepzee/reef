/** The row on Home of what somebody used lately. */

import { afterEach, expect, mock, test } from "bun:test";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import { wholeApi } from "../testApi";

let answer: () => Promise<unknown>;

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: class extends Error {},
  apiGet: () => answer(),
}));

const { UsedLately } = await import("./UsedLately");

const show = () => render(<MemoryRouter><UsedLately /></MemoryRouter>);

afterEach(cleanup);

test("each kind leads to its own page, in the order given", async () => {
  answer = async () => ({
    items: [
      { kind: "artifact", space: "trip", id: "a1", title: "Route", artifact_kind: "html" },
      { kind: "file", space: "trip", key: "attachments/x", filename: "ticket.pdf", mime: "application/pdf" },
      { kind: "engram", space: "my home", path: "bins.md", title: "" },
    ],
  });
  show();
  await screen.findByRole("heading", { name: "Used lately" });
  const links = screen.getAllByRole("link");
  expect(links.map((link) => link.getAttribute("href"))).toEqual([
    "/s/trip/artifact/a1",
    "/api/files/trip/attachments/x",
    "/s/my%20home/engram/bins.md",
  ]);
  expect(links[1]!.textContent).toBe("ticket.pdfPDF · trip");
  expect(links[2]!.textContent).toBe("bins.mdEngram · my home");
});

test("without use, or without an answer, there is no row", async () => {
  for (const each of [async () => ({ items: [] }), async () => ({}), () => Promise.reject(new Error("no"))]) {
    answer = each;
    const { container } = show();
    await new Promise((done) => setTimeout(done, 5));
    expect(container.innerHTML).toBe("");
    cleanup();
  }
});
