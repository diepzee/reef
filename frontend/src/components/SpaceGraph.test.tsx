/**
 * The space graph: a picture of the whole reef.
 *
 * A drawing that carries information has to describe itself, or it is
 * simply absent for anyone not looking at it. `organisms.test.ts` and
 * `spaceColor.test.ts` already cover the geometry and hues underneath.
 */

import { afterEach, expect, test } from "bun:test";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";

import {
  FIT_VIEW,
  MAX_ZOOM,
  SpaceGraph,
  clampView,
  constrainNodeDragToCluster,
  counterScale,
  fitScale,
  interpolateView,
  labelZoomStep,
  layoutClusters,
  layoutThings,
  orderSpacesForMinimalCrossings,
  panView,
  pinchScale,
  screenToGraph,
  wheelPan,
  wheelZoomFactor,
  zoomAboutPoint,
} from "./SpaceGraph";
import { graphSpaces } from "../graphThings";

/** Says which page the router is on. */
function Where() {
  return <span data-testid="where">{useLocation().pathname}</span>;
}
const where = () => screen.getByTestId("where").textContent;

/** Render the graph for `spaces`, under the contexts it expects. */
function renderGraph(spaces: unknown[], extras: unknown = null) {
  return render(
    <MemoryRouter>
      <SpaceGraph index={spaces as never} extras={extras as never} />
      <Where />
    </MemoryRouter>,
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

/** The status line, which says how much is shown. */
const status = () => screen.getByRole("status").textContent;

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
  const ordered = orderSpacesForMinimalCrossings(graphSpaces([
    mk("a", "c"),
    mk("b", "d"),
    mk("c", "a"),
    mk("d", "b"),
  ] as never, null));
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
  const clusters = layoutClusters(graphSpaces(many as never, null));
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
  const clusters = layoutClusters(graphSpaces([space("dense", 24)] as never, null));
  const { nodes } = layoutThings(clusters);
  expect(nodes).toHaveLength(24);
  for (let i = 0; i < nodes.length; i++) {
    for (let j = i + 1; j < nodes.length; j++) {
      const dist = Math.hypot(nodes[i]!.x - nodes[j]!.x, nodes[i]!.y - nodes[j]!.y);
      expect(dist).toBeGreaterThan(18);
    }
  }
});

test("a dot never sits on a line between two others, which would look like links it does not have", () => {
  const row = space("ops", 5);
  const link = (from: number, to: number) => row.engrams[from]!.references.push({ space: "ops", path: `p${to}.md` } as never);
  // P0 goes in the middle; P1-P3 and P2-P4 would run straight through it.
  for (const [from, to] of [[0, 1], [0, 2], [0, 3], [0, 4], [1, 3], [2, 4]] as const) link(from, to);
  for (const spaces of [[row], [row, space("a", 3), space("b", 3), space("c", 1)]]) {
    const { nodes, edges, nodeMap } = layoutThings(layoutClusters(graphSpaces(spaces as never, null)));
    expect(edges.filter((edge) => !edge.cross)).toHaveLength(6);
    for (const edge of edges) {
      const from = nodeMap.get(edge.from)!;
      const to = nodeMap.get(edge.to)!;
      const length = Math.hypot(to.x - from.x, to.y - from.y);
      for (const node of nodes) {
        if (node === from || node === to) continue;
        const along = ((node.x - from.x) * (to.x - from.x) + (node.y - from.y) * (to.y - from.y)) / length ** 2;
        if (along <= 0 || along >= 1) continue;
        const away = Math.abs((node.x - from.x) * (to.y - from.y) - (node.y - from.y) * (to.x - from.x)) / length;
        expect(away).toBeGreaterThan(12);
      }
    }
  }
});

test("a click chooses a thing, so that its links and the bar stay; the next click opens it", () => {
  const { container } = renderGraph([hub("trip", 4)]);
  const node = container.querySelector(".graph-draggable")!;
  fireEvent.mouseEnter(node);
  expect(screen.getByRole("link", { name: "Open engram" })).toBeTruthy();
  fireEvent.mouseLeave(node);
  expect(screen.queryByRole("link", { name: "Open engram" })).toBeNull();

  expect(fireEvent.click(node, { detail: 1 })).toBe(false); // Stays on the page.
  expect(node.getAttribute("aria-current")).toBe("true");
  expect(screen.getByRole("link", { name: "Open engram" }).getAttribute("href")).toBe("/s/trip/engram/p0.md");
  expect(screen.getByText("engram in trip, 1 link")).toBeTruthy();
  // Itself and what it links to stay lit.
  expect(container.querySelectorAll(".graph-draggable:not(.graph-dimmed)")).toHaveLength(2);

  fireEvent.keyDown(node, { key: "Escape" });
  expect(container.querySelectorAll(".graph-draggable.graph-dimmed")).toHaveLength(0);

  fireEvent.click(node, { detail: 1 });
  let left = false;
  const seen = (event: Event) => {
    left = event.defaultPrevented; // The router took it, so it goes to the page.
  };
  document.addEventListener("click", seen);
  fireEvent.click(node, { detail: 1 });
  document.removeEventListener("click", seen);
  expect(left).toBe(true);
  expect(where()).toBe("/s/trip/engram/p0.md");
});

// --- Zoom and pan ----------------------------------------------------------

const FIT_VIEWBOX = "0 0 1040 640";

/** A ctrl+wheel (what browsers send for a trackpad pinch) or plain wheel event. */
function wheel(target: Element, init: WheelEventInit): WheelEvent {
  const event = new window.WheelEvent("wheel", { bubbles: true, cancelable: true, ...init });
  fireEvent(target, event);
  return event;
}

test("zooming about a point keeps that point where it was on screen", () => {
  const box = { left: 30, top: 50, width: 1040, height: 640 };
  const before = { k: 1.6, x: 120, y: 80 };
  const pointer = [400, 300] as const;
  const anchor = screenToGraph(before, box, ...pointer);
  const after = zoomAboutPoint(before, 3.2, anchor.x, anchor.y);
  const again = screenToGraph(after, box, ...pointer);
  expect(after.k).toBe(3.2);
  expect(again.x).toBeCloseTo(anchor.x, 9);
  expect(again.y).toBeCloseTo(anchor.y, 9);
});

test("zoom stays between the whole graph and the maximum", () => {
  expect(zoomAboutPoint(FIT_VIEW, 0.2, 500, 300)).toEqual(FIT_VIEW);
  expect(zoomAboutPoint(FIT_VIEW, 99, 520, 320).k).toBe(MAX_ZOOM);
  // Zooming all the way out from anywhere lands on the exact fit view.
  expect(zoomAboutPoint({ k: 4, x: 700, y: 400 }, 1, 900, 500)).toEqual(FIT_VIEW);
});

test("panning cannot push the graph off the canvas", () => {
  expect(panView(FIT_VIEW, 300, -200)).toEqual(FIT_VIEW);
  const zoomed = { k: 2, x: 100, y: 100 };
  expect(panView(zoomed, -5000, -5000)).toEqual({ k: 2, x: 0, y: 0 });
  expect(panView(zoomed, 5000, 5000)).toEqual({ k: 2, x: 520, y: 320 });
  expect(clampView({ k: 0.5, x: -40, y: 900 })).toEqual(FIT_VIEW);
});

test("a wheel pan hands the scroll back to the page at the edge", () => {
  const atBottom = { k: 2, x: 100, y: 320 };
  expect(wheelPan(atBottom, 0, 40)).toBeNull();
  // Sideways jitter on a mostly vertical scroll does not hold on to the gesture.
  expect(wheelPan(atBottom, 2, 40)).toBeNull();
  expect(wheelPan(atBottom, 0, -40)).toEqual({ k: 2, x: 100, y: 280 });
  expect(wheelPan(atBottom, 30, 5)).toEqual({ k: 2, x: 130, y: 320 });
});

test("screen positions convert to graph coordinates at any view", () => {
  // The box is twice the canvas size, so one graph unit is two pixels at fit.
  const box = { left: 10, top: 20, width: 2080, height: 1280 };
  expect(fitScale(box.width, box.height)).toBe(2);
  expect(screenToGraph(FIT_VIEW, box, 10, 20)).toEqual({ x: 0, y: 0 });
  expect(screenToGraph(FIT_VIEW, box, 1050, 660)).toEqual({ x: 520, y: 320 });
  const zoomed = screenToGraph({ k: 4, x: 100, y: 50 }, box, 10 + 800, 20 + 400);
  expect(zoomed.x).toBeCloseTo(200, 9);
  expect(zoomed.y).toBeCloseTo(100, 9);
  // A box wider than the canvas shape centres the drawing (bars left and right).
  const wide = { left: 0, top: 0, width: 1240, height: 640 };
  expect(screenToGraph(FIT_VIEW, wide, 100, 0).x).toBeCloseTo(0, 9);
  expect(screenToGraph(FIT_VIEW, wide, 1140, 640)).toEqual({ x: 1040, y: 640 });
});

test("pinch distance becomes a zoom multiplier", () => {
  expect(pinchScale(100, 250)).toBe(2.5);
  expect(pinchScale(200, 100)).toBe(0.5);
  expect(pinchScale(0, 100)).toBe(1);
  expect(pinchScale(100, 0)).toBe(1);
});

test("one wheel notch zooms by a calm, bounded step", () => {
  expect(wheelZoomFactor(0)).toBe(1);
  expect(wheelZoomFactor(-5)).toBeCloseTo(Math.exp(0.05), 12);
  expect(wheelZoomFactor(5) * wheelZoomFactor(-5)).toBeCloseTo(1, 12);
  // A mouse wheel notch (100px, or 3 lines) is capped.
  expect(wheelZoomFactor(-100)).toBeCloseTo(Math.exp(0.4), 12);
  expect(wheelZoomFactor(3, 1)).toBeCloseTo(Math.exp(-0.4), 12);
});

test("labels and strokes grow far slower than the picture", () => {
  expect(counterScale(1)).toBe(1);
  // At 4x the picture is 4 times larger; text is only about 1.4 times larger.
  expect(4 * counterScale(4)).toBeCloseTo(Math.SQRT2, 9);
  expect(labelZoomStep(1)).toBe(1);
  expect(labelZoomStep(1.4)).toBe(1);
  expect(labelZoomStep(2)).toBe(2);
  expect(labelZoomStep(3.9)).toBeCloseTo(2 * Math.SQRT2, 9);
  expect(labelZoomStep(5)).toBe(4);
});

test("an animated zoom keeps its fixed point fixed on the way", () => {
  const box = { left: 0, top: 0, width: 1040, height: 640 };
  const from = { k: 1.5, x: 100, y: 60 };
  const to = zoomAboutPoint(from, 3, 400, 250);
  const screenOf = (v: typeof from) => (400 - v.x) * v.k;
  expect(interpolateView(from, to, 0)).toEqual(from);
  expect(interpolateView(from, to, 1).k).toBeCloseTo(3, 9);
  expect(screenOf(interpolateView(from, to, 0.37))).toBeCloseTo(screenOf(from), 9);
  expect(screenToGraph(to, box, screenOf(from), 0).x).toBeCloseTo(400, 9);
});

test("the graph opens on the whole picture, and Fit returns to exactly that", () => {
  renderGraph([space("trip", 3), space("home", 3)]);
  const svg = screen.getByRole("img");
  expect(svg.getAttribute("viewBox")).toBe(FIT_VIEWBOX);
  expect(svg.getAttribute("style")).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
  fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
  // Zooming in keeps the middle of the picture in the middle.
  const [x, y, w, h] = svg.getAttribute("viewBox")!.split(" ").map(Number);
  expect(w).toBeCloseTo(1040 / 2.25, 9);
  expect(x! + w! / 2).toBeCloseTo(520, 9);
  expect(y! + h! / 2).toBeCloseTo(320, 9);
  expect(svg.classList.contains("zoomed")).toBe(true);

  fireEvent.click(screen.getByRole("button", { name: "Fit" }));
  expect(svg.getAttribute("viewBox")).toBe(FIT_VIEWBOX);
  expect((svg as unknown as SVGSVGElement).style.getPropertyValue("--graph-s")).toBe("");
  expect(svg.classList.contains("zoomed")).toBe(false);
});

test("zoom buttons stop at the limits without losing focus", () => {
  renderGraph([space("trip", 3)]);
  const svg = screen.getByRole("img");
  const zoomIn = screen.getByRole("button", { name: "Zoom in" });
  const zoomOut = screen.getByRole("button", { name: "Zoom out" });
  expect(zoomOut.getAttribute("aria-disabled")).toBe("true");
  fireEvent.click(zoomOut);
  expect(svg.getAttribute("viewBox")).toBe(FIT_VIEWBOX);
  for (let i = 0; i < 8; i++) fireEvent.click(zoomIn);
  expect(svg.getAttribute("viewBox")).toBe(`416 256 ${1040 / MAX_ZOOM} ${640 / MAX_ZOOM}`);
  expect(zoomIn.getAttribute("aria-disabled")).toBe("true");
  expect((zoomIn as HTMLButtonElement).disabled).toBe(false);
});

test("plus, minus, 0 and the arrow keys work when the graph has focus", () => {
  renderGraph([space("trip", 3)]);
  const svg = screen.getByRole("img");
  // Arrow keys at fit have nothing to move, so the page keeps them.
  expect(fireEvent.keyDown(svg, { key: "ArrowDown" })).toBe(true);
  expect(fireEvent.keyDown(svg, { key: "+" })).toBe(false);
  expect(svg.getAttribute("viewBox")).not.toBe(FIT_VIEWBOX);
  const zoomedIn = svg.getAttribute("viewBox")!;
  expect(fireEvent.keyDown(svg, { key: "ArrowRight" })).toBe(false);
  const [x] = svg.getAttribute("viewBox")!.split(" ").map(Number);
  expect(x).toBeGreaterThan(Number(zoomedIn.split(" ")[0]));
  // Browser shortcuts such as Ctrl + plus are left alone.
  const untouched = svg.getAttribute("viewBox");
  expect(fireEvent.keyDown(svg, { key: "+", ctrlKey: true })).toBe(true);
  expect(svg.getAttribute("viewBox")).toBe(untouched);
  fireEvent.keyDown(svg, { key: "-" });
  expect(svg.getAttribute("viewBox")).toBe(FIT_VIEWBOX);
  fireEvent.keyDown(svg, { key: "+" });
  fireEvent.keyDown(svg, { key: "0" });
  expect(svg.getAttribute("viewBox")).toBe(FIT_VIEWBOX);
});

test("keys pressed outside the graph are not taken", () => {
  renderGraph([space("trip", 3)]);
  const svg = screen.getByRole("img");
  expect(fireEvent.keyDown(screen.getByRole("button", { name: "Fit" }), { key: "+" })).toBe(true);
  expect(fireEvent.keyDown(document.body, { key: "+" })).toBe(true);
  expect(svg.getAttribute("viewBox")).toBe(FIT_VIEWBOX);
});

test("a plain wheel is left to the page; a pinch or Ctrl + wheel zooms", () => {
  renderGraph([space("trip", 3)]);
  const svg = screen.getByRole("img");

  const plain = wheel(svg, { deltaY: 120 });
  expect(plain.defaultPrevented).toBe(false);
  expect(svg.getAttribute("viewBox")).toBe(FIT_VIEWBOX);

  const pinch = wheel(svg, { deltaY: -30, ctrlKey: true, clientX: 0, clientY: 0 });
  expect(pinch.defaultPrevented).toBe(true);
  const [x, y, w] = svg.getAttribute("viewBox")!.split(" ").map(Number);
  expect(w).toBeCloseTo(1040 / Math.exp(0.3), 9);
  // The pointer was at the top-left corner, so that corner stays put.
  expect(x).toBe(0);
  expect(y).toBe(0);

  // Zoomed in, a plain wheel pans until the edge, then goes back to the page.
  expect(wheel(svg, { deltaY: 50 }).defaultPrevented).toBe(true);
  expect(Number(svg.getAttribute("viewBox")!.split(" ")[1])).toBeGreaterThan(0);
  expect(wheel(svg, { deltaY: 5000 }).defaultPrevented).toBe(true);
  expect(wheel(svg, { deltaY: 50 }).defaultPrevented).toBe(false);

  // Zooming out past the whole graph still belongs to the graph, not the browser.
  expect(wheel(svg, { deltaY: 4000, metaKey: true }).defaultPrevented).toBe(true);
  expect(wheel(svg, { deltaY: 40, ctrlKey: true }).defaultPrevented).toBe(true);
});

test("dragging the background moves the view only when zoomed in", () => {
  renderGraph([space("trip", 3)]);
  const svg = screen.getByRole("img");
  const drag = () => {
    fireEvent.pointerDown(svg, { button: 0, clientX: 300, clientY: 300, pointerId: 1 });
    fireEvent.pointerMove(svg, { clientX: 240, clientY: 270, pointerId: 1 });
    fireEvent.pointerUp(svg, { clientX: 240, clientY: 270, pointerId: 1 });
  };
  drag();
  expect(svg.getAttribute("viewBox")).toBe(FIT_VIEWBOX);

  fireEvent.keyDown(svg, { key: "+" });
  const [x0, y0] = svg.getAttribute("viewBox")!.split(" ").map(Number);
  drag();
  const [x1, y1] = svg.getAttribute("viewBox")!.split(" ").map(Number);
  // Dragging left and up shows what lies to the right and below.
  expect(x1! - x0!).toBeCloseTo(60 / 1.5, 9);
  expect(y1! - y0!).toBeCloseTo(30 / 1.5, 9);
});

test("a node drag moves the node, not the view, when zoomed in", () => {
  const { container } = renderGraph([space("trip", 2)]);
  const svg = screen.getByRole("img");
  fireEvent.keyDown(svg, { key: "+" });
  fireEvent.keyDown(svg, { key: "+" });
  const viewBox = svg.getAttribute("viewBox");
  const nodeGroup = container.querySelector(".graph-draggable g") as SVGGElement;
  const position = () =>
    nodeGroup.getAttribute("transform")!.match(/-?[\d.]+/g)!.map(Number) as [number, number];
  const [beforeX, beforeY] = position();

  fireEvent.pointerDown(nodeGroup, { button: 0, clientX: 100, clientY: 100, pointerId: 1 });
  fireEvent.pointerMove(svg, { clientX: 145, clientY: 127, pointerId: 1 });
  fireEvent.pointerUp(svg, { clientX: 145, clientY: 127, pointerId: 1 });

  expect(svg.getAttribute("viewBox")).toBe(viewBox);
  // 45 x 27 pointer pixels at 2.25x are 20 x 12 graph units: the node follows the pointer.
  const [afterX, afterY] = position();
  expect(afterX - beforeX).toBeCloseTo(20, 6);
  expect(afterY - beforeY).toBeCloseTo(12, 6);
});

test("two fingers pinch the graph, and lifting them opens nothing", () => {
  const { container } = renderGraph([space("trip", 2)]);
  const svg = screen.getByRole("img");
  const nodeLink = container.querySelector(".graph-draggable") as SVGElement;
  const touch = (pointerId: number, clientX: number, clientY: number) => ({
    button: 0,
    pointerType: "touch",
    pointerId,
    clientX,
    clientY,
  });
  fireEvent.pointerDown(nodeLink, touch(1, 100, 100));
  fireEvent.pointerDown(svg, touch(2, 200, 100));
  fireEvent.pointerMove(svg, touch(2, 300, 100));
  const [, , w] = svg.getAttribute("viewBox")!.split(" ").map(Number);
  expect(w).toBeCloseTo(1040 / 2, 9);
  fireEvent.pointerUp(svg, touch(2, 300, 100));
  fireEvent.pointerUp(svg, touch(1, 100, 100));
  // The finger that rested on a node must not open it.
  expect(fireEvent.click(nodeLink)).toBe(false);
});

test("a name shows when it has room, and zooming in makes room for more", () => {
  const { container } = renderGraph(
    ["a", "b", "c", "d"].map((alias) => {
      const made = space(alias, 24);
      return { ...made, engrams: made.engrams.map((each) => ({ ...each, title: `A longer name ${each.title}` })) };
    }),
  );
  const svg = screen.getByRole("img");
  const names = () => container.querySelectorAll(".graph-node-label").length;
  const before = names();
  expect(before).toBeGreaterThan(0);
  expect(before).toBeLessThan(96);
  for (let i = 0; i < 4; i++) fireEvent.keyDown(svg, { key: "+" });
  expect(names()).toBeGreaterThan(before);
  fireEvent.keyDown(svg, { key: "0" });
  expect(names()).toBe(before);
});

// --- Crowded spaces --------------------------------------------------------

/** A space where every engram links to the last one, and `far` links out. */
function hub(alias: string, count: number, far?: string) {
  const made = space(alias, count);
  made.engrams.forEach((engram, i) => {
    const last = { space: alias, path: `p${count - 1}.md` };
    Object.assign(engram, {
      references: i === count - 1 ? [] : [last, ...(far && i === 3 ? [{ space: far, path: "p0.md" }] : [])],
    });
  });
  return made;
}

test("a space of 32 draws every engram and every link, and says 32", () => {
  const { container } = renderGraph([hub("personal", 32)]);
  expect(container.querySelectorAll(".graph-draggable .graph-node-dot")).toHaveLength(32);
  expect(container.querySelectorAll(".graph-edge-internal")).toHaveLength(31);
  expect(status()).toBe("32 shown");
});

test("dots stay apart and inside their ring, also with many spaces", () => {
  for (const sizes of [[25], [150], [400], [150, 40], [150, 150, 150], [150, 60, 5, 30], Array(8).fill(150)]) {
    const spaces = sizes.map((count: number, i: number) => hub(`s${i}`, count, `s${(i + 1) % sizes.length}`));
    const clusters = layoutClusters(graphSpaces(spaces as never, null));
    clusters.forEach((a, i) =>
      clusters.slice(i + 1).forEach((b) =>
        expect(Math.hypot(a.cx - b.cx, a.cy - b.cy)).toBeGreaterThan(a.radius + b.radius),
      ),
    );
    renderGraph(spaces);
    const dots = [...document.querySelectorAll(".graph-draggable > g")].map((group) => {
      const [x, y] = group.getAttribute("transform")!.match(/-?[\d.]+/g)!.map(Number);
      return { x: x!, y: y!, r: Number(group.querySelector(".graph-node-dot")!.getAttribute("r")) };
    });
    expect(dots).toHaveLength(sizes.reduce((sum: number, n: number) => sum + Math.min(n, 150), 0));
    dots.forEach((a, i) => {
      expect(clusters.some((c) => Math.hypot(a.x - c.cx, a.y - c.cy) + a.r <= c.radius)).toBe(true);
      dots.slice(i + 1).forEach((b) => {
        if (Math.hypot(a.x - b.x, a.y - b.y) <= a.r + b.r) throw new Error(`overlap in ${sizes}`);
      });
    });
    cleanup();
  }
});

test("a very large space keeps the best-connected engrams, wherever their path sorts", () => {
  const { container } = renderGraph([hub("work", 400)]);
  expect(screen.getByText("150 best-connected of 400")).toBeTruthy();
  expect(container.querySelectorAll(".graph-draggable .graph-node-dot")).toHaveLength(150);
  // p399 is last in the index and linked by all others.
  expect(screen.getByText("work/p399.md")).toBeTruthy();
});

test("a crowded space names its best-connected engrams, and what the pointed one links to", () => {
  const { container } = renderGraph([hub("personal", 60)]);
  const names = () => [...container.querySelectorAll(".graph-node-label")].map((label) => label.textContent);
  expect(names()).toContain("P59");
  expect(names().length).toBeLessThanOrEqual(8);
  const node = screen.getByText("personal/p20.md").closest(".graph-draggable")!;
  fireEvent.mouseEnter(node);
  expect(names()).toEqual(["P59"]);
  expect(container.querySelector(".graph-node-pill-text")!.textContent).toBe("P20");
});

// --- Finding engrams -------------------------------------------------------

test("a search lights the engrams it finds, names them, and says how many", () => {
  const { container } = renderGraph([hub("personal", 60), space("home", 20)]);
  const lit = () =>
    [...container.querySelectorAll(".graph-draggable:not(.graph-dimmed) title")].map((title) => title.textContent);
  const names = () => [...container.querySelectorAll(".graph-node-label")].map((label) => label.textContent);
  const field = screen.getByRole("searchbox", { name: "Find in the graph" });
  const before = names();

  fireEvent.change(field, { target: { value: "p12" } });
  expect(lit()).toEqual(["personal/p12.md", "home/p12.md"]);
  expect(names().sort()).toEqual(["P12", "P12"]);
  expect(screen.getByRole("status").textContent).toBe("2 of 80 match");
  // The link of a found engram stays bright, so its place in the whole shows.
  expect(container.querySelectorAll(".graph-edge-internal:not(.graph-dimmed)")).toHaveLength(1);

  // Every word must be there, in any order; the name of the space counts too.
  fireEvent.change(field, { target: { value: "HOME p12" } });
  expect(lit()).toEqual(["home/p12.md"]);
  expect(status()).toBe("1 of 80 match");

  fireEvent.change(field, { target: { value: "nowhere" } });
  expect(lit()).toEqual([]);
  expect(screen.getByRole("status").textContent).toBe("0 of 80 match");

  fireEvent.keyDown(field, { key: "Escape" });
  expect(lit()).toHaveLength(80);
  expect(names()).toEqual(before);
  expect(status()).toBe("80 shown");
});

test("a hash in the search finds only that tag", () => {
  const team = space("team", 3);
  const engrams = team.engrams.map((engram, at) => ({
    ...engram,
    tags: at === 1 ? ["Car"] : [],
    description: at === 2 ? "about a car" : "",
  }));
  renderGraph([{ ...team, engrams }]);
  const field = screen.getByRole("searchbox", { name: "Find in the graph" });
  fireEvent.change(field, { target: { value: "#car" } });
  expect(status()).toBe("1 of 3 match");
  fireEvent.change(field, { target: { value: "car" } });
  expect(status()).toBe("2 of 3 match");
});

test("Enter in the search goes to the best-connected engram it found", () => {
  renderGraph([hub("personal", 60)]);
  const field = screen.getByRole("searchbox", { name: "Find in the graph" });
  fireEvent.change(field, { target: { value: "p5" } });
  fireEvent.keyDown(field, { key: "Enter" });
  // p5 and p50 to p59 match; all others link to p59.
  expect(document.activeElement?.textContent).toContain("personal/p59.md");
});

test("a search says when an engram it found is too many to draw", () => {
  renderGraph([hub("work", 400)]);
  fireEvent.change(screen.getByRole("searchbox", { name: "Find in the graph" }), { target: { value: "p399" } });
  expect(status()).toBe("1 of 150 match");
  const hidden = Array.from({ length: 400 }, (_, i) => `work/p${i}.md`).find((name) => !screen.queryByText(name))!;
  const word = hidden.slice(5);
  fireEvent.change(screen.getByRole("searchbox", { name: "Find in the graph" }), { target: { value: word } });
  expect(screen.getByRole("status").textContent).toMatch(/not in the graph/);
});

// --- Files, artifacts and filters ------------------------------------------

/** One artifact made from p0 and linked by p1, and one file attached to p0, in "home". */
const EXTRAS = {
  artifacts: [
    {
      space: "home", artifact: "a1", title: "Energy per month", description: "", tags: [],
      links: [{ path: "p0.md", how: "made" }, { path: "p1.md", how: "text" }],
    },
  ],
  files: [
    {
      space: "home", key: "attachments/f1", filename: "warranty.pdf", mime: "application/pdf",
      description: "", tags: [], links: [{ path: "p0.md", how: "made" }],
    },
  ],
  loose: 6,
  used: ["home/p0.md", "home/artifact/a1"],
};
const titles = (selector = ".graph-draggable title") =>
  [...document.querySelectorAll(selector)].map((title) => title.textContent);
const press = (name: RegExp) => fireEvent.click(screen.getByRole("button", { name }));

test("an artifact and a file have their own shape, line and page", () => {
  const { container } = renderGraph([space("home", 3)], EXTRAS);
  for (const kind of ["engram", "artifact", "file"]) {
    expect(container.querySelectorAll(`.graph-draggable .graph-node-dot-${kind}`)).toHaveLength(kind === "engram" ? 3 : 1);
  }
  expect(container.querySelectorAll(".graph-edges line")).toHaveLength(3);
  expect(container.querySelectorAll(".graph-edge-made")).toHaveLength(2);
  const link = (name: string) => screen.getByRole("link", { name });
  expect(link("Energy per month, artifact in home, 2 links").getAttribute("href")).toBe("/s/home/artifact/a1");
  const file = link("warranty.pdf, file in home, 1 link");
  expect(file.getAttribute("href")).toBe("/api/files/home/attachments/f1");
  expect(file.getAttribute("target")).toBe("_blank");
  expect(screen.getByText("6 files and artifacts have no links, so they aren't drawn.")).toBeTruthy();
});

test("a kind, a space and a number of links leave the rest out, and one button brings it back", () => {
  renderGraph([space("home", 3), space("work", 2)], EXTRAS);
  expect(status()).toBe("7 shown");
  expect(screen.queryByRole("button", { name: "Clear filters" })).toBeNull();

  press(/^Files/);
  expect(titles()).not.toContain("home/warranty.pdf");
  expect(status()).toBe("6 of 7 shown");

  fireEvent.change(screen.getByRole("combobox", { name: "Space" }), { target: { value: "home" } });
  expect(status()).toBe("4 of 7 shown");
  expect(screen.getByRole("button", { name: "Engrams 3" })).toBeTruthy();

  fireEvent.change(screen.getByRole("combobox", { name: "Number of links" }), { target: { value: "2" } });
  expect(titles()).toEqual(["home/p0.md", "home/Energy per month"]);

  press(/^Clear filters/);
  expect(status()).toBe("7 shown");
  expect(document.activeElement).toBe(screen.getByRole("searchbox"));
});

test("Used lately fades the rest and moves nothing", () => {
  renderGraph([space("home", 3)], EXTRAS);
  const places = () => [...document.querySelectorAll(".graph-draggable > g")].map((group) => group.getAttribute("transform"));
  const before = places();
  press(/^Used lately/);
  expect(titles(".graph-draggable:not(.graph-dimmed) title")).toEqual(["home/p0.md", "home/Energy per month"]);
  expect(places()).toEqual(before);
  expect(status()).toBe("2 of 5 match");
});

test("filters that leave nothing say so", () => {
  renderGraph([space("home", 3)], EXTRAS);
  fireEvent.change(screen.getByRole("combobox", { name: "Number of links" }), { target: { value: "5" } });
  expect(screen.getByText("Nothing matches these filters.")).toBeTruthy();
  fireEvent.click(screen.getAllByRole("button", { name: "Clear filters" })[1]!);
  expect(status()).toBe("5 shown");
});

test("in a very large space engrams go first, and files can be asked for", () => {
  renderGraph([space("home", 149)], EXTRAS);
  const pressed = (name: RegExp) => screen.getByRole("button", { name }).getAttribute("aria-pressed");
  expect([pressed(/^Engrams/), pressed(/^Artifacts/), pressed(/^Files/)]).toEqual(["true", "false", "false"]);
  expect(status()).toBe("149 of 151 shown");
  press(/^Files/);
  press(/^Engrams/);
  expect(titles()).toEqual(["home/warranty.pdf"]);
});

test("a thing with more links is bigger, also when a filter hides them", () => {
  renderGraph([hub("home", 10)], EXTRAS);
  const sizeOf = (name: string) =>
    Number(screen.getByText(name).closest(".graph-draggable")!.querySelector(".graph-node-dot")!.getAttribute("r"));
  expect(sizeOf("home/p9.md")).toBeGreaterThan(sizeOf("home/p5.md"));
  const before = sizeOf("home/p0.md");
  press(/^Files/);
  expect(sizeOf("home/p0.md")).toBe(before);
});

/** Click as a mouse or a finger does; Enter and screen readers send no count. */
const choose = (node: Element) => fireEvent.click(node, { detail: 1 });
const thing = (name: RegExp) => screen.getByRole("link", { name });
const bright = () => titles(".graph-draggable:not(.graph-dimmed) title");
const placeOf = (name: RegExp) => thing(name).querySelector("g")!.getAttribute("transform");
const chosen = () => document.querySelector(".graph-draggable[aria-current]");

test("a search or another filter takes over from what was chosen", () => {
  renderGraph([space("home", 3)], EXTRAS);
  choose(thing(/^P2, engram/));
  expect(bright()).toEqual(["home/p2.md"]);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "p1" } });
  expect(bright()).toEqual(["home/p1.md"]);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "" } });
  expect(chosen()).toBeNull();

  choose(thing(/^warranty/));
  press(/^Files/);
  press(/^Files/);
  expect(chosen()).toBeNull();
});

test("moving the view keeps what was chosen; a click on an empty place, also in a ring, lets go", () => {
  const { container } = renderGraph([space("home", 3)], EXTRAS);
  const svg = screen.getByRole("img");
  const ring = container.querySelector(".graph-cluster-ring")!;
  fireEvent.keyDown(svg, { key: "+" });
  for (const place of [svg, ring]) {
    choose(thing(/^P2, engram/));
    fireEvent.pointerDown(place, { button: 0, clientX: 300, clientY: 300, pointerId: 1 });
    fireEvent.pointerMove(svg, { clientX: 240, clientY: 270, pointerId: 1 });
    fireEvent.pointerUp(svg, { clientX: 240, clientY: 270, pointerId: 1 });
    expect(chosen()).not.toBeNull();
    fireEvent.pointerDown(place, { button: 0, clientX: 300, clientY: 300, pointerId: 1 });
    fireEvent.pointerUp(place, { clientX: 300, clientY: 300, pointerId: 1 });
    expect(chosen()).toBeNull();
  }
});

test("leaving things out lays the graph out again, and forgets what was dragged", () => {
  renderGraph([space("home", 3), space("work", 2)], EXTRAS);
  const start = placeOf(/^P0, engram in home/);
  const drag = () => {
    fireEvent.pointerDown(thing(/^P0, engram in home/), { button: 0, clientX: 300, clientY: 300, pointerId: 1 });
    fireEvent.pointerMove(screen.getByRole("img"), { clientX: 330, clientY: 320, pointerId: 1 });
    fireEvent.pointerUp(screen.getByRole("img"), { clientX: 330, clientY: 320, pointerId: 1 });
  };
  drag();
  expect(placeOf(/^P0, engram in home/)).not.toBe(start);
  fireEvent.change(screen.getByRole("combobox", { name: "Space" }), { target: { value: "home" } });
  expect(placeOf(/^P0, engram in home/)).not.toBe(start);
  expect(screen.queryByRole("button", { name: "Reset layout" })).toBeNull();
  press(/^Clear filters/);
  expect(placeOf(/^P0, engram in home/)).toBe(start);
});

test("Enter opens at once, because focus already shows the links, and Escape stops showing them", () => {
  renderGraph([space("home", 3)], EXTRAS);
  const node = thing(/^P2, engram/);
  fireEvent.focus(node);
  expect(bright()).toEqual(["home/p2.md"]);
  fireEvent.keyDown(node, { key: "Escape" });
  expect(bright()).toHaveLength(5);
  fireEvent.click(node, { detail: 0 });
  expect(where()).toBe("/s/home/engram/p2.md");
});

test("a file whose only link is not in the graph is counted, not drawn", () => {
  const file = { ...EXTRAS.files[0]!, key: "attachments/f2", filename: "hidden.pdf", links: [{ path: "meta/persona.md", how: "text" }] };
  renderGraph([space("home", 3)], { ...EXTRAS, files: [...EXTRAS.files, file] });
  expect(titles()).not.toContain("home/hidden.pdf");
  expect(screen.getByText("7 files and artifacts have no links, so they aren't drawn.")).toBeTruthy();
});
