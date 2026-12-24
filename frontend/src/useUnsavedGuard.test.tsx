/**
 * Unit tests for `useUnsavedGuard` (Points 9 & 10):
 * - Browser Back/Forward (`popstate`) warns when dirty and reverts on Cancel.
 * - Clicking a download link (`<a download>`) does NOT prompt.
 */

import { afterEach, beforeEach, expect, test } from "bun:test";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

import { useUnsavedGuard } from "./useUnsavedGuard";

const realConfirm = window.confirm;
const realHistoryGo = window.history.go;
let confirmAnswer = false;
let confirmCalls = 0;
let goCalls: number[] = [];

function Harness({ dirty }: { dirty: boolean }) {
  useUnsavedGuard(dirty);
  return (
    <div>
      <a href="/app/artifacts">Back to list</a>
      <a href="blob:fake-url" download="artifact-v1.csv">
        Download file
      </a>
    </div>
  );
}

beforeEach(() => {
  confirmAnswer = false;
  confirmCalls = 0;
  goCalls = [];
  window.confirm = () => {
    confirmCalls += 1;
    return confirmAnswer;
  };
  window.history.go = ((delta?: number) => {
    goCalls.push(delta ?? 0);
  }) as typeof window.history.go;
});

afterEach(() => {
  cleanup();
  window.confirm = realConfirm;
  window.history.go = realHistoryGo;
});

test("Point 10: clicking a download link never triggers the unsaved warning", () => {
  render(<Harness dirty={true} />);
  const dl = screen.getByRole("link", { name: "Download file" });
  const allowed = fireEvent.click(dl);
  expect(confirmCalls).toBe(0);
  expect(allowed).toBe(true);

  const nav = screen.getByRole("link", { name: "Back to list" });
  const blocked = fireEvent.click(nav);
  expect(confirmCalls).toBe(1);
  expect(blocked).toBe(false);
});

test("Point 9: popstate (Back/Forward) warns when dirty and reverts history delta on Cancel", () => {
  window.history.replaceState({ idx: 2 }, "", "/app/s/personal/artifact/a1");
  render(<Harness dirty={true} />);

  // Simulate Back button moving to idx 1; listener cancels and reverts by +1.
  window.history.replaceState({ idx: 1 }, "", "/app/artifacts");
  let routerSawIt = false;
  const routerListener = () => {
    routerSawIt = true;
  };
  window.addEventListener("popstate", routerListener);
  window.dispatchEvent(new PopStateEvent("popstate", { state: { idx: 1 } }));
  window.removeEventListener("popstate", routerListener);

  expect(confirmCalls).toBe(1);
  expect(routerSawIt).toBe(false);
  expect(goCalls).toEqual([1]);
});
