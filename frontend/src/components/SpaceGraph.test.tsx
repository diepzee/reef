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
import {
  SpaceGraph,
  constrainNodeDragToCluster,
  layoutClusters,
  layoutEngrams,
  orderSpacesForMinimalCrossings,
} from "./SpaceGraph";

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

test("dragging a node past its ring wall keeps it inside and pushes the ring", () => {
  const res = constrainNodeDragToCluster(500, 300, 300, 300, 100);
  // Ring center pushed right; node sits on the inner wall (radius - 14 = 86).
  expect(res.clusterCx).toBeGreaterThan(300);
  const distFromCenter = Math.hypot(res.nodeX - res.clusterCx, res.nodeY - res.clusterCy);
  expect(distFromCenter).toBeLessThanOrEqual(86.01);
});

test("space rings never overlap even with 12 spaces", () => {
  const many = Array.from({ length: 12 }, (_, i) => space(`s${i}`, 6));
  const clusters = layoutClusters(many as never);
  for (let i = 0; i < clusters.length; i++) {
    for (let j = i + 1; j < clusters.length; j++) {
      const dist = Math.hypot(
        clusters[i]!.cx - clusters[j]!.cx,
        clusters[i]!.cy - clusters[j]!.cy,
      );
      expect(dist).toBeGreaterThan(clusters[i]!.radius + clusters[j]!.radius);
    }
  }
});

test("24 engrams in one space stay separated without stacking", () => {
  const clusters = layoutClusters([space("dense", 24)] as never);
  const { nodes } = layoutEngrams(clusters);
  expect(nodes).toHaveLength(24);
  for (let i = 0; i < nodes.length; i++) {
    for (let j = i + 1; j < nodes.length; j++) {
      const dist = Math.hypot(nodes[i]!.x - nodes[j]!.x, nodes[i]!.y - nodes[j]!.y);
      expect(dist).toBeGreaterThan(18);
    }
  }
});

test("inspector bar keeps the last hovered node pinned so its links are reachable", () => {
  const { container } = renderGraph([space("trip", 2)]);
  const nodeLink = container.querySelector(".graph-draggable") as SVGElement;
  fireEvent.mouseEnter(nodeLink);
  fireEvent.mouseLeave(nodeLink);
  expect(screen.getByText("Open space")).toBeDefined();
  expect(screen.getByText("Open engram")).toBeDefined();
});
