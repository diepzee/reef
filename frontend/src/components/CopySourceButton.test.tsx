import "../testSetup";
import { afterEach, expect, test } from "bun:test";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

import { CopySourceButton } from "./CopySourceButton";

afterEach(cleanup);

function clipboard(writeText: (text: string) => Promise<void>) {
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
}

test("copies the source and says so", async () => {
  const copied: string[] = [];
  clipboard(async (text) => void copied.push(text));
  render(<CopySourceButton source="<p>Hi</p>" />);
  fireEvent.click(screen.getByRole("button", { name: "Copy source" }));
  expect(await screen.findByRole("button", { name: "Copied" })).toBeTruthy();
  expect(copied).toEqual(["<p>Hi</p>"]);
});

test("says in words when copying fails", async () => {
  clipboard(() => Promise.reject(new Error("denied")));
  render(<CopySourceButton source="x" />);
  fireEvent.click(screen.getByRole("button", { name: "Copy source" }));
  expect(await screen.findByText("Could not copy")).toBeTruthy();
});
