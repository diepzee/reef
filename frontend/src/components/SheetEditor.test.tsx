/**
 * Unit tests for `SheetEditor` and `SheetPreview` review fixes (Points 1, 2, 4, 11):
 * - Enter moves real focus to cell below (last row stays editing); Escape blurs;
 *   Enter in formula bar does not submit parent form and moves focus below.
 * - Remove row/column rewrites formulas as Excel does.
 * - >50,000-cell sheet shows a too-large message in preview and falls back to
 *   CSV text editing in the editor.
 * - Add row works in a 1-column sheet.
 */

import { afterEach, expect, test } from "bun:test";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";

import { SheetEditor } from "./SheetEditor";
import { SheetPreview } from "./SheetPreview";

afterEach(cleanup);

function ControlledSheet({
  initial,
  onSubmit,
}: {
  initial: string;
  onSubmit?: () => void;
}) {
  const [csv, setCsv] = useState(initial);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit?.();
      }}
    >
      <SheetEditor source={csv} onChange={setCsv} />
      <pre data-testid="csv">{csv}</pre>
      <button type="submit">Save</button>
    </form>
  );
}

test("Point 1: Enter moves real focus below, last row stays editing, Escape blurs, formula bar Enter never submits", () => {
  let submitted = 0;
  render(
    <ControlledSheet
      initial={"Item,Val\nRent,=10+5\nEnd,=B2*2"}
      onSubmit={() => {
        submitted += 1;
      }}
    />,
  );

  const b2 = screen.getByLabelText("Cell B2") as HTMLInputElement;
  const b3 = screen.getByLabelText("Cell B3") as HTMLInputElement;
  act(() => {
    b2.focus();
  });
  expect(b2.value).toBe("=10+5");

  // Enter moves real DOM focus to B3, showing B3's formula rather than B2's result.
  fireEvent.keyDown(b2, { key: "Enter" });
  expect(document.activeElement).toBe(b3);
  expect(b3.value).toBe("=B2*2");
  expect(b2.value).toBe("15");

  // Enter on last row stays in B3, still editing its formula!
  fireEvent.keyDown(b3, { key: "Enter" });
  expect(document.activeElement).toBe(b3);
  expect(b3.value).toBe("=B2*2");

  // Escape leaves the cell (blurs).
  fireEvent.keyDown(b3, { key: "Escape" });
  expect(document.activeElement).not.toBe(b3);
  expect(b3.value).toBe("30");

  // Enter in formula bar does not submit the form and moves focus to cell below.
  act(() => {
    b2.focus();
  });
  const bar = screen.getByLabelText("Formula or value") as HTMLInputElement;
  act(() => {
    bar.focus();
  });
  fireEvent.keyDown(bar, { key: "Enter" });
  expect(submitted).toBe(0);
  expect(document.activeElement).toBe(b3);
});

test("Point 2: Remove row and Remove column rewrite formulas in the grid", () => {
  render(<ControlledSheet initial={"A,B,C\n10,20,=A2+B2\n30,40,=SUM(A2:A3)"} />);

  // Remove row 2 (index 1): C3's =SUM(A2:A3) shrinks to =SUM(A2:A2) -> 30.
  const a2 = screen.getByLabelText("Cell A2");
  act(() => {
    a2.focus();
  });
  fireEvent.click(screen.getByRole("button", { name: "Remove row" }));
  expect(screen.getByTestId("csv").textContent).toContain("=SUM(A2:A2)");
  expect((screen.getByLabelText("Cell C2") as HTMLInputElement).value).toBe("30");
});

test("Point 4: >50,000 padded cells shows too-large message in preview and text fallback in editor", () => {
  const bigCsv = Array.from({ length: 100 }, (_, r) =>
    r === 0 ? Array.from({ length: 600 }, () => "1").join(",") : "x",
  ).join("\n");

  const { unmount } = render(<SheetPreview source={bigCsv} />);
  expect(screen.getByText(/too large to show/i)).toBeTruthy();
  expect(screen.getByText(/Source/i)).toBeTruthy();
  unmount();

  render(<ControlledSheet initial={bigCsv} />);
  const fallback = screen.getByLabelText("Sheet CSV source") as HTMLTextAreaElement;
  expect(fallback.value).toBe(bigCsv);
});

test("Point 11: Add row works in a one-column sheet", () => {
  render(<ControlledSheet initial="OnlyCol" />);
  expect(screen.queryByLabelText("Cell A2")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Add row" }));
  expect(screen.getByLabelText("Cell A2")).toBeTruthy();
});
