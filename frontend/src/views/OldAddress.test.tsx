/** Addresses of pages that are gone lead to the same things in the one list. */

import { afterEach, expect, test } from "bun:test";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";

import OldAddress from "./OldAddress";

function Where() {
  const { pathname, search } = useLocation();
  return <p data-testid="where">{pathname + search}</p>;
}

/** Where an old address ends up. */
function from(address: string): string {
  render(
    <MemoryRouter initialEntries={[address]}>
      <Routes>
        <Route path="/index" element={<OldAddress kind="engram" />} />
        <Route path="/files" element={<OldAddress kind="file" />} />
        <Route path="/artifacts" element={<OldAddress kind="artifact" />} />
        <Route path="/tags" element={<OldAddress />} />
        <Route path="*" element={<Where />} />
      </Routes>
    </MemoryRouter>,
  );
  const found = screen.getByTestId("where").textContent!;
  cleanup();
  return found;
}

afterEach(cleanup);

test("each old page leads to its kind, in the same space, folder and search", () => {
  expect(from("/index")).toBe("/?kind=engram");
  expect(from("/index?space=my%20team")).toBe("/s/my%20team?kind=engram");
  expect(from("/files?q=%23car")).toBe("/?kind=file&q=%23car");
  // A folder page showed the artifacts of the folder too.
  expect(from("/files?space=trip&folder=f1")).toBe("/s/trip?folder=f1");
  expect(from("/artifacts?space=trip&folder=unsorted")).toBe("/s/trip?folder=unsorted");
  // A folder without its space cannot be opened.
  expect(from("/files?folder=unsorted")).toBe("/?kind=file");
});

test("a tag leads to a search for exactly that tag", () => {
  expect(from("/tags?tag=car")).toBe("/?q=%23car");
  expect(from("/tags?tag=home+insurance")).toBe("/?q=%23%22home+insurance%22");
  expect(from("/tags")).toBe("/");
});
