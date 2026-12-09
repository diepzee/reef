/**
 * The space graph: a picture of the whole reef.
 *
 * A drawing that carries information has to describe itself, or it is
 * simply absent for anyone not looking at it. `organisms.test.ts` and
 * `spaceColor.test.ts` already cover the geometry and hues underneath.
 */

import { afterEach, expect, test } from "bun:test";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import { AppearanceContext } from "../useAppearance";
import { SpaceGraph, orderSpacesForMinimalCrossings } from "./SpaceGraph";

/** Render the graph for `spaces`, under the contexts it expects. */
function renderGraph(spaces: unknown[]) {
  return render(
    <AppearanceContext.Provider
      value={{ appearance: {} as never, setAppearance: () => {} }}
    >
      <MemoryRouter>
        <SpaceGraph spaces={spaces as never} />
      </MemoryRouter>
    </AppearanceContext.Provider>,
  );
}

/** One space's index row, with `engrams` engrams in it. */
function space(alias: string, engrams = 2) {
  return {
    alias,
    version: 1,
    engrams: Array.from({ length: engrams }, (_, i) => ({
      path: `p${i}.md`,
      title: `P${i}`,
      tags: [],
      references: [],
      size: 10,
      updated: "2026-08-13T10:00:00Z",
    })),
    attachments: [],
  };
}

afterEach(cleanup);

test("the drawing describes itself rather than being a silent picture", () => {
  renderGraph([space("trip"), space("home")]);
  expect(screen.getByRole("img")).toBeDefined();
  // aria-labelledby points at a title and description that actually exist.
  const svg = screen.getByRole("img");
  for (const id of (svg.getAttribute("aria-labelledby") ?? "").split(/\s+/)) {
    expect(document.getElementById(id)).not.toBeNull();
  }
});

test("an empty reef still renders instead of throwing", () => {
  // A brand-new account reaches this before it has made anything.
  const { container } = renderGraph([]);
  expect(container.querySelector("svg")).not.toBeNull();
});

test("a space with no engrams is drawn too", () => {
  const { container } = renderGraph([space("trip", 0)]);
  expect(container.querySelector("svg")).not.toBeNull();
});

test("reorders spaces around the circle to untangle crossing links", () => {
  const mk = (alias: string, refSpace: string) => ({
    alias,
    version: 1,
    engrams: [
      {
        path: "a.md",
        title: "A",
        tags: [],
        description: "",
        references: [{ space: refSpace, path: "a.md" }],
        size: 10,
        version: 1,
        updated: "2026-08-13T10:00:00Z",
        last_editor: null,
      },
    ],
    attachments: [],
  });

  // In input order [a, b, c, d], edges (a,c) and (b,d) cross in the middle.
  const ordered = orderSpacesForMinimalCrossings([
    mk("a", "c"),
    mk("b", "d"),
    mk("c", "a"),
    mk("d", "b"),
  ]);
  const pos = (name: string) => ordered.findIndex((s) => s.alias === name);
  const stepDist = (x: number, y: number) => {
    const d = Math.abs(x - y);
    return Math.min(d, 4 - d);
  };
  // Optimal ordering puts linked pairs adjacent (step distance 1, zero crossings).
  expect(stepDist(pos("a"), pos("c"))).toBe(1);
  expect(stepDist(pos("b"), pos("d"))).toBe(1);
});

test("nodes can be dragged and the layout can be reset", () => {
  const { container } = renderGraph([space("trip", 2)]);
  const svg = screen.getByRole("img");
  const nodeLink = container.querySelector(".graph-draggable") as SVGElement;
  const nodeGroup = nodeLink.querySelector("g") as SVGGElement;
  const before = nodeGroup.getAttribute("transform");

  fireEvent.pointerDown(nodeLink, { button: 0, clientX: 100, clientY: 100, pointerId: 1 });
  fireEvent.pointerMove(svg, { clientX: 160, clientY: 140, pointerId: 1 });
  fireEvent.pointerUp(svg, { clientX: 160, clientY: 140, pointerId: 1 });

  expect(nodeGroup.getAttribute("transform")).not.toBe(before);
  const reset = screen.getByRole("button", { name: "Reset layout" });
  fireEvent.click(reset);
  expect(nodeGroup.getAttribute("transform")).toBe(before);
});
