/**
 * Precision Grid Memory Graph (G3 — Space Network).
 *
 * Pure deterministic SVG using simple shapes and straight lines, echoing the
 * Single Fold logo: a circle is an engram, a diamond an artifact, a page a file.
 *
 * Layout & interaction:
 * - Spaces are ordered around the canvas to minimize cross-space chord crossings
 *   and total edge length, with non-overlapping cluster radii at any space count.
 * - Things inside each space are oriented toward the spaces they link to: on
 *   concentric rings up to 24, and on an even spiral in a crowded space, where
 *   linked things sit near each other and only the best-connected are named.
 * - Cluster labels sit outward from the graph center; thing labels pick from
 *   8 candidate slots around each node to avoid crossing lines, other nodes,
 *   and other labels.
 * - Dots stay inside their space ring; pushing one against the wall nudges the
 *   ring along. The first click chooses a thing, the second opens it.
 * - Zoom and pan change the SVG viewBox only, so "Fit" is the original
 *   `0 0 WIDTH HEIGHT` view. Labels, dots and strokes are counter-scaled by a
 *   damped factor so zooming in makes room instead of bigger blobs.
 */

import { useCallback, useEffect, useMemo, useRef, useState, type AnchorHTMLAttributes } from "react";
import { Link } from "react-router-dom";

import {
  KINDS,
  graphSpaces,
  keptSpaces,
  matching,
  thingRef,
  type GraphExtras,
  type GraphFilters,
  type GraphSpace,
  type GraphThing,
} from "../graphThings";
import { artifactUrl, resourceApiUrl } from "../resourceUrls";
import { spaceConnections } from "../spaceGraph";
import type { SpaceIndex } from "../types";
import type { ItemKind } from "../useItems";
import { GraphFilterBar, KindMark, KindShape } from "./GraphFilterBar";
import { ResourceLink } from "./ResourceLink";

export interface GraphNode {
  id: string;
  space: string;
  thing: GraphThing;
  x: number;
  y: number;
  degree: number;
}

export interface GraphEdge {
  id: string;
  from: string;
  to: string;
  cross: boolean;
  /** Made from it or attached to it: no text has this link. */
  made: boolean;
}

export interface SpaceCluster {
  space: GraphSpace;
  cx: number;
  cy: number;
  radius: number;
}

interface Rect {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

interface LabelPlacement {
  x: number;
  y: number;
  anchor: "start" | "middle" | "end";
  rect: Rect;
  /** The best slot still sits on another label or another thing's dot. */
  overlaps: boolean;
  /** One of the few names a crowded space always shows. */
  named: boolean;
}

interface RelativeLabelPlacement {
  relX: number;
  relY: number;
  anchor: "start" | "middle" | "end";
  overlaps: boolean;
  named: boolean;
}

/**
 * The part of the canvas on screen: zoom factor `k` (1 = the whole graph) and
 * the top-left corner of the visible area, in graph units.
 */
export interface GraphView {
  k: number;
  x: number;
  y: number;
}

interface ScreenBox {
  left: number;
  top: number;
  width: number;
  height: number;
}

interface Offset {
  dx: number;
  dy: number;
}

type DragState =
  | {
      kind: "node";
      id: string;
      space: string;
      pointerId: number;
      startSvgX: number;
      startSvgY: number;
      startNodeX: number;
      startNodeY: number;
      moved: boolean;
    }
  | {
      kind: "cluster";
      space: string;
      pointerId: number;
      startSvgX: number;
      startSvgY: number;
      originDx: number;
      originDy: number;
      moved: boolean;
    }
  | {
      kind: "pan";
      pointerId: number;
      startClientX: number;
      startClientY: number;
      startView: GraphView;
      startScrollLeft: number;
      moved: boolean;
    };

const WIDTH = 1040;
const HEIGHT = 640;
/** Up to this many things, a space uses rings and has room for every name. */
const RING_NODES = 24;
/** More dots than this in one ring cannot be told apart. */
export const MAX_NODES_PER_SPACE = 150;
/** How many names a crowded space shows before zooming in or pointing. */
const NAMES_WHEN_CROWDED = 8;
const DRAG_THRESHOLD = 4;
const RING_WALL_PAD = 14;
/** How far a dot stays from a line that is not its own, and from another dot. */
const LINE_CLEARANCE = 16;
const DOT_CLEARANCE = 24;

/** The whole graph: the view the graph opens with, and what "Fit" returns to. */
export const FIT_VIEW: GraphView = { k: 1, x: 0, y: 0 };
export const MAX_ZOOM = 5;
const ZOOM_STEP = 1.5;
const KEY_PAN_FRACTION = 0.15;
const ZOOM_ANIMATION_MS = 160;

/** How big a dot is before zooming: bigger with more links, up to six. */
function dotRadius(links: number): number {
  return 4.8 + Math.min(links, 6) * 0.6;
}

function shortLabel(text: string, limit = 20): string {
  return text.length > limit ? `${text.slice(0, limit - 1)}…` : text;
}

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value));
}

/**
 * Order spaces around the circle to minimize cross-space chord crossings and
 * total weighted chord length.
 */
export function orderSpacesForMinimalCrossings(spaces: GraphSpace[]): GraphSpace[] {
  const n = spaces.length;
  if (n <= 3) return spaces;

  const indexOf = new Map(spaces.map((s, i) => [s.alias, i]));
  const edges: Array<{ a: number; b: number; w: number }> = [];
  const weightMap = new Map<string, number>();

  for (const s of spaces) {
    const a = indexOf.get(s.alias)!;
    for (const thing of s.things) {
      for (const ref of thing.references ?? []) {
        const b = indexOf.get(ref.space);
        if (b === undefined || b === a) continue;
        const lo = Math.min(a, b);
        const hi = Math.max(a, b);
        const key = `${lo}:${hi}`;
        weightMap.set(key, (weightMap.get(key) ?? 0) + 1);
      }
    }
  }
  for (const [key, w] of weightMap) {
    const [lo, hi] = key.split(":").map(Number);
    edges.push({ a: lo!, b: hi!, w });
  }
  if (edges.length === 0) return spaces;

  function scoreOrder(perm: number[]): number {
    const pos = new Array<number>(n);
    for (let i = 0; i < n; i++) pos[perm[i]!] = i;

    let crossings = 0;
    let chordLength = 0;
    for (let i = 0; i < edges.length; i++) {
      const e1 = edges[i]!;
      const p1a = Math.min(pos[e1.a]!, pos[e1.b]!);
      const p1b = Math.max(pos[e1.a]!, pos[e1.b]!);
      const stepDist = Math.min(p1b - p1a, n - (p1b - p1a));
      chordLength += e1.w * stepDist;

      for (let j = i + 1; j < edges.length; j++) {
        const e2 = edges[j]!;
        if (e1.a === e2.a || e1.a === e2.b || e1.b === e2.a || e1.b === e2.b) continue;
        const p2a = Math.min(pos[e2.a]!, pos[e2.b]!);
        const p2b = Math.max(pos[e2.a]!, pos[e2.b]!);
        const intersects =
          (p1a < p2a && p2a < p1b && p1b < p2b) || (p2a < p1a && p1a < p2b && p2b < p1b);
        if (intersects) crossings += e1.w * e2.w;
      }
    }
    return crossings * 1000 + chordLength;
  }

  if (n <= 7) {
    const rest = Array.from({ length: n - 1 }, (_, i) => i + 1);
    let bestPerm = Array.from({ length: n }, (_, i) => i);
    let bestScore = scoreOrder(bestPerm);

    function permute(start: number) {
      if (start === rest.length) {
        const candidate = [0, ...rest];
        const s = scoreOrder(candidate);
        if (s < bestScore) {
          bestScore = s;
          bestPerm = candidate;
        }
        return;
      }
      for (let i = start; i < rest.length; i++) {
        [rest[start], rest[i]] = [rest[i]!, rest[start]!];
        permute(start + 1);
        [rest[start], rest[i]] = [rest[i]!, rest[start]!];
      }
    }
    permute(0);
    return bestPerm.map((idx) => spaces[idx]!);
  }

  const order = Array.from({ length: n }, (_, i) => i);
  let bestScore = scoreOrder(order);
  let improved = true;
  while (improved) {
    improved = false;
    for (let i = 1; i < n - 1; i++) {
      for (let j = i + 1; j < n; j++) {
        [order[i], order[j]] = [order[j]!, order[i]!];
        const s = scoreOrder(order);
        if (s < bestScore) {
          bestScore = s;
          improved = true;
        } else {
          [order[i], order[j]] = [order[j]!, order[i]!];
        }
      }
    }
  }
  return order.map((idx) => spaces[idx]!);
}

/** How far a space's ring grows for its things: 0 up to 24 of them, 1 at the most drawn. */
function crowding(space: GraphSpace): number {
  return clamp((space.things.length - RING_NODES) / (MAX_NODES_PER_SPACE - RING_NODES), 0, 1);
}

/** Deterministic cluster centres guaranteed never to overlap at any space count. */
export function layoutClusters(spaces: GraphSpace[]): SpaceCluster[] {
  const ordered = orderSpacesForMinimalCrossings(spaces);
  const count = ordered.length;
  if (count === 0) return [];
  if (count === 1) {
    return [{ space: ordered[0]!, cx: WIDTH / 2, cy: HEIGHT / 2, radius: 220 + 30 * crowding(ordered[0]!) }];
  }
  if (count === 2) {
    return [
      { space: ordered[0]!, cx: 310, cy: HEIGHT / 2, radius: 132 + 63 * crowding(ordered[0]!) },
      { space: ordered[1]!, cx: 730, cy: HEIGHT / 2, radius: 132 + 63 * crowding(ordered[1]!) },
    ];
  }
  if (count === 3) {
    const coords = [
      { cx: WIDTH / 2, cy: 195 },
      { cx: 745, cy: 435 },
      { cx: 295, cy: 435 },
    ];
    return ordered.map((space, i) => ({
      space,
      cx: coords[i]!.cx,
      cy: coords[i]!.cy,
      radius: 98 + Math.min(18, Math.sqrt(space.things.length) * 4) + 34 * crowding(space),
    }));
  }
  if (count === 4) {
    const coords = [
      { cx: 290, cy: 190 },
      { cx: 750, cy: 190 },
      { cx: 750, cy: 450 },
      { cx: 290, cy: 450 },
    ];
    return ordered.map((space, i) => ({
      space,
      cx: coords[i]!.cx,
      cy: coords[i]!.cy,
      radius: Math.min(112, 92 + Math.min(16, Math.sqrt(space.things.length) * 4)),
    }));
  }

  const rx = count <= 6 ? 335 : 390;
  const ry = count <= 6 ? 175 : 210;
  const startAngle = count % 2 === 0 ? -Math.PI / 2 + Math.PI / count : -Math.PI / 2;
  const centers = ordered.map((_, index) => {
    const angle = startAngle + (index * Math.PI * 2) / count;
    return {
      cx: WIDTH / 2 + Math.cos(angle) * rx,
      cy: HEIGHT / 2 + Math.sin(angle) * ry,
    };
  });

  // Cap cluster radius strictly below half the shortest neighbour distance.
  let minDist = Infinity;
  for (let i = 0; i < centers.length; i++) {
    for (let j = i + 1; j < centers.length; j++) {
      const d = Math.hypot(centers[i]!.cx - centers[j]!.cx, centers[i]!.cy - centers[j]!.cy);
      if (d < minDist) minDist = d;
    }
  }
  const maxSafeRadius = Math.max(38, Math.floor(minDist * 0.44));
  const baseRadius = Math.min(count <= 6 ? 86 : 70, maxSafeRadius - 8);

  return ordered.map((space, index) => {
    const sizeBoost = Math.min(12, Math.sqrt(space.things.length) * 3);
    return {
      space,
      cx: centers[index]!.cx,
      cy: centers[index]!.cy,
      radius: Math.min(maxSafeRadius, baseRadius + sizeBoost),
    };
  });
}

/**
 * Choose the things to draw: all of them, or in a very large space the ones
 * with the most links, in or out. Ties keep the order of the index.
 */
export function drawnThings(spaces: GraphSpace[]): Map<string, GraphThing[]> {
  return new Map(
    spaces.map((space) => {
      if (space.things.length <= MAX_NODES_PER_SPACE) return [space.alias, space.things];
      return [
        space.alias,
        [...space.things].sort((a, b) => b.links - a.links).slice(0, MAX_NODES_PER_SPACE),
      ];
    }),
  );
}

/** The distance between neighbours when `count` dots share a ring of this radius. */
function dotSpacing(radius: number, count: number): number {
  return (1.6 * Math.max(8, radius - RING_WALL_PAD)) / Math.sqrt(count);
}

/** How much the dots of a space shrink to stay apart; 1 when there is room. */
function dotScaleOf(cluster: SpaceCluster): number {
  const count = Math.min(cluster.space.things.length, MAX_NODES_PER_SPACE);
  return count <= RING_NODES ? 1 : Math.min(1, dotSpacing(cluster.radius, count) / 18);
}

/**
 * Give each thing of a crowded space a place on an even (sunflower) spiral.
 *
 * The next one placed is always the one with the most neighbours already
 * there, and it takes the free place nearest to them. That keeps lines short.
 * Things that link to another space lean towards it, and those without links
 * fill what is left.
 */
function crowdedPlaces(
  cluster: SpaceCluster,
  items: Array<{ id: string; thing: GraphThing; desiredAngle: number | null }>,
): Map<string, { x: number; y: number }> {
  const reach = Math.max(8, cluster.radius - RING_WALL_PAD);
  const free = items.map((_, i) => {
    const r = reach * Math.sqrt((i + 0.5) / items.length);
    const angle = i * Math.PI * (3 - Math.sqrt(5));
    return { x: cluster.cx + Math.cos(angle) * r, y: cluster.cy + Math.sin(angle) * r };
  });

  const neighbours = new Map<string, Set<string>>(items.map((item) => [item.id, new Set()]));
  for (const item of items) {
    for (const ref of item.thing.references ?? []) {
      const other = thingRef(ref.space, ref.path);
      if (other === item.id || !neighbours.has(other)) continue;
      neighbours.get(item.id)!.add(other);
      neighbours.get(other)!.add(item.id);
    }
  }

  const places = new Map<string, { x: number; y: number }>();
  const waiting = [...items];
  while (waiting.length > 0) {
    let next = 0;
    let bestScore = -1;
    waiting.forEach((item, i) => {
      const near = neighbours.get(item.id)!;
      const placed = [...near].filter((id) => places.has(id)).length;
      const score = placed * 1000 + near.size + (item.desiredAngle === null ? 0 : 0.5);
      if (score > bestScore) {
        bestScore = score;
        next = i;
      }
    });
    const item = waiting.splice(next, 1)[0]!;
    const pulls = [...neighbours.get(item.id)!].flatMap((id) => places.get(id) ?? []);
    if (item.desiredAngle !== null) {
      pulls.push({
        x: cluster.cx + Math.cos(item.desiredAngle) * reach,
        y: cluster.cy + Math.sin(item.desiredAngle) * reach,
      });
    }
    const goalX = pulls.length ? pulls.reduce((sum, p) => sum + p.x, 0) / pulls.length : cluster.cx;
    const goalY = pulls.length ? pulls.reduce((sum, p) => sum + p.y, 0) / pulls.length : cluster.cy;
    let nearest = 0;
    for (let i = 1; i < free.length; i++) {
      const gain =
        Math.hypot(free[nearest]!.x - goalX, free[nearest]!.y - goalY) -
        Math.hypot(free[i]!.x - goalX, free[i]!.y - goalY);
      if (gain > 0) nearest = i;
    }
    places.set(item.id, free.splice(nearest, 1)[0]!);
  }
  return places;
}

/**
 * Move dots off lines that are not theirs: a line through a dot reads as two links.
 *
 * Each pass pushes such a dot straight away from the line, inside its ring.
 * Crowded spaces are left as they are: there is no room to do this in them.
 */
function clearLines(clusters: SpaceCluster[], nodes: GraphNode[], edges: GraphEdge[], nodeMap: Map<string, GraphNode>): void {
  const roomy = new Map(
    clusters.filter((c) => c.space.things.length <= RING_NODES).map((c) => [c.space.alias, c]),
  );
  for (let pass = 0; pass < 24; pass++) {
    let moved = false;
    for (const node of nodes) {
      const cluster = roomy.get(node.space);
      if (!cluster) continue;
      for (const edge of edges) {
        if (edge.from === node.id || edge.to === node.id) continue;
        const from = nodeMap.get(edge.from)!;
        const to = nodeMap.get(edge.to)!;
        const dx = to.x - from.x;
        const dy = to.y - from.y;
        const length = Math.hypot(dx, dy) || 1;
        const along = ((node.x - from.x) * dx + (node.y - from.y) * dy) / length ** 2;
        if (along <= 0 || along >= 1) continue;
        const side = ((node.x - from.x) * dy - (node.y - from.y) * dx) / length;
        if (Math.abs(side) >= LINE_CLEARANCE) continue;
        const push = (side < 0 ? -1 : 1) * (LINE_CLEARANCE + 1) - side;
        const x = node.x + (dy / length) * push;
        const y = node.y - (dx / length) * push;
        if (Math.hypot(x - cluster.cx, y - cluster.cy) > cluster.radius - RING_WALL_PAD) continue;
        if (nodes.some((other) => other !== node && Math.hypot(other.x - x, other.y - y) < DOT_CLEARANCE)) continue;
        node.x = x;
        node.y = y;
        moved = true;
      }
    }
    if (!moved) return;
  }
}

/**
 * Place things on distinct concentric rings inside each space cluster, orienting
 * cross-linked things toward the external clusters they connect to.
 */
export function layoutThings(clusters: SpaceCluster[]): {
  nodes: GraphNode[];
  edges: GraphEdge[];
  nodeMap: Map<string, GraphNode>;
} {
  const clusterByAlias = new Map(clusters.map((c) => [c.space.alias, c]));
  const drawn = drawnThings(clusters.map((c) => c.space));

  const pullVectors = new Map<string, { vx: number; vy: number; count: number }>();
  const addPull = (id: string, dx: number, dy: number) => {
    const len = Math.hypot(dx, dy) || 1;
    const cur = pullVectors.get(id) ?? { vx: 0, vy: 0, count: 0 };
    cur.vx += dx / len;
    cur.vy += dy / len;
    cur.count += 1;
    pullVectors.set(id, cur);
  };

  for (const cluster of clusters) {
    const shown = drawn.get(cluster.space.alias)!;
    for (const thing of shown) {
      const fromId = thingRef(cluster.space.alias, thing.path);
      for (const ref of thing.references ?? []) {
        if (ref.space === cluster.space.alias) continue;
        const targetCluster = clusterByAlias.get(ref.space);
        if (!targetCluster) continue;
        addPull(fromId, targetCluster.cx - cluster.cx, targetCluster.cy - cluster.cy);
        addPull(
          thingRef(ref.space, ref.path),
          cluster.cx - targetCluster.cx,
          cluster.cy - targetCluster.cy,
        );
      }
    }
  }

  const nodes: GraphNode[] = [];
  const nodeMap = new Map<string, GraphNode>();

  for (const cluster of clusters) {
    const shown = drawn.get(cluster.space.alias)!;
    const n = shown.length;
    if (n === 0) continue;

    const enriched = shown.map((thing) => {
      const id = thingRef(cluster.space.alias, thing.path);
      const pull = pullVectors.get(id);
      const desiredAngle =
        pull && (Math.abs(pull.vx) > 0.01 || Math.abs(pull.vy) > 0.01)
          ? Math.atan2(pull.vy, pull.vx)
          : null;
      return { thing, id, desiredAngle, pullCount: pull?.count ?? 0 };
    });

    if (n > RING_NODES) {
      const places = crowdedPlaces(cluster, enriched);
      for (const { id, thing } of enriched) {
        const node: GraphNode = {
          id,
          space: cluster.space.alias,
          thing,
          ...places.get(id)!,
          degree: 0,
        };
        nodes.push(node);
        nodeMap.set(id, node);
      }
      continue;
    }

    // Reserve a center node when n >= 5 so concentric rings stay spacious.
    let centerItem: (typeof enriched)[number] | null = null;
    let ringItems = enriched;
    if (n >= 5) {
      centerItem = enriched.find((item) => item.desiredAngle === null) ?? enriched[enriched.length - 1]!;
      ringItems = enriched.filter((item) => item !== centerItem);
    }

    // Place pulled nodes first (sorted by desired angle), followed by unpulled nodes.
    const pulled = ringItems
      .filter((i) => i.desiredAngle !== null)
      .sort((a, b) => a.desiredAngle! - b.desiredAngle!);
    const unpulled = ringItems.filter((i) => i.desiredAngle === null);
    const orderedRing = [...pulled, ...unpulled];

    if (centerItem) {
      const node: GraphNode = {
        id: centerItem.id,
        space: cluster.space.alias,
        thing: centerItem.thing,
        x: cluster.cx,
        y: cluster.cy,
        degree: 0,
      };
      nodes.push(node);
      nodeMap.set(node.id, node);
    }

    const ringCount = orderedRing.length;
    if (ringCount === 1) {
      const only = orderedRing[0]!;
      const r = only.desiredAngle !== null ? cluster.radius * 0.22 : 0;
      const node: GraphNode = {
        id: only.id,
        space: cluster.space.alias,
        thing: only.thing,
        x: cluster.cx + (only.desiredAngle !== null ? Math.cos(only.desiredAngle) * r : 0),
        y: cluster.cy + (only.desiredAngle !== null ? Math.sin(only.desiredAngle) * r : 0),
        degree: 0,
      };
      nodes.push(node);
      nodeMap.set(node.id, node);
    } else if (ringCount > 1) {
      // Split into 1, 2, or 3 distinct concentric rings so nodes never stack.
      const rings: Array<{ items: typeof orderedRing; radiusFactor: number }> = [];
      if (ringCount <= 8) {
        rings.push({ items: orderedRing, radiusFactor: 0.58 });
      } else if (ringCount <= 17) {
        const innerCount = Math.min(6, Math.floor(ringCount / 3) + 1);
        rings.push({ items: orderedRing.slice(ringCount - innerCount), radiusFactor: 0.42 });
        rings.push({ items: orderedRing.slice(0, ringCount - innerCount), radiusFactor: 0.79 });
      } else {
        // 18..23 ring items (19..24 total with center): 3 distinct rings (5 + 8 + up to 10).
        const outerCount = Math.min(11, Math.ceil(ringCount * 0.46));
        const midCount = Math.min(8, Math.ceil((ringCount - outerCount) * 0.6));
        const innerCount = ringCount - outerCount - midCount;
        rings.push({ items: orderedRing.slice(outerCount + midCount), radiusFactor: 0.34 });
        rings.push({ items: orderedRing.slice(outerCount, outerCount + midCount), radiusFactor: 0.61 });
        rings.push({ items: orderedRing.slice(0, outerCount), radiusFactor: 0.85 });
        void innerCount;
      }

      const usableRadius = Math.max(20, cluster.radius - RING_WALL_PAD);
      rings.forEach((ringDef, ringIdx) => {
        const items = ringDef.items;
        if (items.length === 0) return;

        // Optimize starting angle for the ring to align cross-linked nodes with their targets.
        let bestOffsetAngle = -Math.PI / 2 + ringIdx * 0.35;
        const hasPulled = items.some((i) => i.desiredAngle !== null);
        if (hasPulled) {
          let bestErr = Infinity;
          for (let step = 0; step < 36; step++) {
            const base = (step * Math.PI * 2) / 36;
            let err = 0;
            for (let i = 0; i < items.length; i++) {
              const item = items[i]!;
              if (item.desiredAngle === null) continue;
              const slotAngle = base + (i * Math.PI * 2) / items.length;
              const diff = Math.atan2(
                Math.sin(slotAngle - item.desiredAngle),
                Math.cos(slotAngle - item.desiredAngle),
              );
              err += diff * diff * item.pullCount;
            }
            if (err < bestErr) {
              bestErr = err;
              bestOffsetAngle = base;
            }
          }
        }

        const r = Math.min(usableRadius, cluster.radius * ringDef.radiusFactor);
        items.forEach((item, idx) => {
          const angle = bestOffsetAngle + (idx * Math.PI * 2) / items.length;
          const node: GraphNode = {
            id: item.id,
            space: cluster.space.alias,
            thing: item.thing,
            x: cluster.cx + Math.cos(angle) * r,
            y: cluster.cy + Math.sin(angle) * r,
            degree: 0,
          };
          nodes.push(node);
          nodeMap.set(node.id, node);
        });
      });
    }
  }

  const seenEdges = new Set<string>();
  const edges: GraphEdge[] = [];
  for (const node of nodes) {
    for (const ref of node.thing.references ?? []) {
      const targetId = thingRef(ref.space, ref.path);
      const target = nodeMap.get(targetId);
      if (!target || targetId === node.id) continue;
      const edgeKey = node.id < targetId ? `${node.id}|${targetId}` : `${targetId}|${node.id}`;
      if (seenEdges.has(edgeKey)) continue;
      seenEdges.add(edgeKey);
      const cross = ref.space !== node.space;
      edges.push({ id: edgeKey, from: node.id, to: targetId, cross, made: Boolean(ref.made) });
      node.degree += 1;
      target.degree += 1;
    }
  }

  clearLines(clusters, nodes, edges, nodeMap);
  return { nodes, edges, nodeMap };
}

function rectsOverlap(a: Rect, b: Rect, pad = 2): boolean {
  return !(
    a.x2 + pad < b.x1 ||
    b.x2 + pad < a.x1 ||
    a.y2 + pad < b.y1 ||
    b.y2 + pad < a.y1
  );
}

/** Liang–Barsky segment-vs-AABB intersection check. */
function segmentIntersectsRect(
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  rect: Rect,
  pad = 3,
): boolean {
  const rx1 = rect.x1 - pad;
  const ry1 = rect.y1 - pad;
  const rx2 = rect.x2 + pad;
  const ry2 = rect.y2 + pad;

  let t0 = 0;
  let t1 = 1;
  const dx = x2 - x1;
  const dy = y2 - y1;
  const checks: Array<[number, number]> = [
    [-dx, x1 - rx1],
    [dx, rx2 - x1],
    [-dy, y1 - ry1],
    [dy, ry2 - y1],
  ];
  for (const [p, q] of checks) {
    if (p === 0) {
      if (q < 0) return false;
    } else {
      const t = q / p;
      if (p < 0) {
        if (t > t1) return false;
        if (t > t0) t0 = t;
      } else {
        if (t < t0) return false;
        if (t < t1) t1 = t;
      }
    }
  }
  return t0 <= t1;
}

/** Place cluster labels outward from the graph center so they never block central edges. */
function computeClusterLabel(cluster: SpaceCluster, totalClusters: number, scale = 1): {
  x: number;
  y: number;
  rect: Rect;
} {
  const placeBelow = totalClusters >= 3 && cluster.cy > HEIGHT / 2 + 10;
  const x = clamp(cluster.cx, 78, WIDTH - 78);
  const y = placeBelow
    ? clamp(cluster.cy + cluster.radius + 17 * scale, 24, HEIGHT - 24)
    : clamp(cluster.cy - cluster.radius - 21 * scale, 18, HEIGHT - 28);
  const halfW = Math.max(cluster.space.alias.length * 4.2, 42) * scale;
  return {
    x,
    y,
    rect: { x1: x - halfW, y1: y - 11 * scale, x2: x + halfW, y2: y + 18 * scale },
  };
}

/**
 * Pick an optimal, collision-avoiding label position around each node from 8
 * candidate slots, penalizing edge crossings, node overlaps, and label overlaps.
 *
 * `scale` is the counter-scale of the labels and dots (1 when the whole graph
 * is shown). A label that still overlaps is not drawn by default, so it does
 * not reserve room either.
 *
 * In a crowded space a name may lie over dots but never over another name.
 * The best-connected things choose first; `names` is how many each space gets.
 */
function computeLabels(
  nodes: GraphNode[],
  edges: GraphEdge[],
  nodeMap: Map<string, GraphNode>,
  clusterLabelRects: Rect[],
  scale: number,
  dotScales: Map<string, number>,
  crowded: Set<string>,
  names = NAMES_WHEN_CROWDED,
  only: Set<string> | null = null,
): Map<string, LabelPlacement> {
  const placed: Rect[] = [...clusterLabelRects];
  const result = new Map<string, LabelPlacement>();

  const order = nodes.filter((n) => !only || only.has(n.id)).sort((a, b) => b.degree - a.degree);
  const namesLeft = new Map([...crowded].map((alias) => [alias, names]));

  for (const node of order) {
    const isCrowded = crowded.has(node.space);
    const label = shortLabel(node.thing.title, 20);
    const width = label.length * 6.3 + 6;
    const height = 14;
    const r = dotRadius(node.thing.links);

    const candidates: Array<{
      x: number;
      y: number;
      anchor: "start" | "middle" | "end";
      rect: Rect;
      bias: number;
    }> = [
      {
        x: node.x,
        y: node.y + r + 13,
        anchor: "middle",
        rect: { x1: node.x - width / 2, y1: node.y + r + 2, x2: node.x + width / 2, y2: node.y + r + 2 + height },
        bias: 0,
      },
      {
        x: node.x,
        y: node.y - r - 6,
        anchor: "middle",
        rect: { x1: node.x - width / 2, y1: node.y - r - 6 - height + 2, x2: node.x + width / 2, y2: node.y - r - 4 },
        bias: 2,
      },
      {
        x: node.x + r + 7,
        y: node.y + 3.5,
        anchor: "start",
        rect: { x1: node.x + r + 6, y1: node.y - height / 2, x2: node.x + r + 6 + width, y2: node.y + height / 2 },
        bias: 3,
      },
      {
        x: node.x - r - 7,
        y: node.y + 3.5,
        anchor: "end",
        rect: { x1: node.x - r - 6 - width, y1: node.y - height / 2, x2: node.x - r - 6, y2: node.y + height / 2 },
        bias: 3,
      },
      {
        x: node.x + r + 5,
        y: node.y + r + 11,
        anchor: "start",
        rect: { x1: node.x + r + 4, y1: node.y + r, x2: node.x + r + 4 + width, y2: node.y + r + height },
        bias: 5,
      },
      {
        x: node.x - r - 5,
        y: node.y + r + 11,
        anchor: "end",
        rect: { x1: node.x - r - 4 - width, y1: node.y + r, x2: node.x - r - 4, y2: node.y + r + height },
        bias: 5,
      },
      {
        x: node.x + r + 5,
        y: node.y - r - 5,
        anchor: "start",
        rect: { x1: node.x + r + 4, y1: node.y - r - 5 - height + 2, x2: node.x + r + 4 + width, y2: node.y - r - 3 },
        bias: 6,
      },
      {
        x: node.x - r - 5,
        y: node.y - r - 5,
        anchor: "end",
        rect: { x1: node.x - r - 4 - width, y1: node.y - r - 5 - height + 2, x2: node.x - r - 4, y2: node.y - r - 3 },
        bias: 6,
      },
    ];

    if (scale !== 1) {
      const shrink = (value: number, origin: number) => origin + (value - origin) * scale;
      for (const c of candidates) {
        c.x = shrink(c.x, node.x);
        c.y = shrink(c.y, node.y);
        c.rect = {
          x1: shrink(c.rect.x1, node.x),
          y1: shrink(c.rect.y1, node.y),
          x2: shrink(c.rect.x2, node.x),
          y2: shrink(c.rect.y2, node.y),
        };
      }
    }

    // Only what comes near this node can matter to any of its slots.
    const span = (width + r + 20) * scale + 10;
    const near: Rect = {
      x1: node.x - span,
      y1: node.y - 40 * scale - 10,
      x2: node.x + span,
      y2: node.y + 40 * scale + 10,
    };
    const nearEdges = edges.flatMap((edge) => {
      const from = nodeMap.get(edge.from);
      const to = nodeMap.get(edge.to);
      if (!from || !to) return [];
      const box: Rect = {
        x1: Math.min(from.x, to.x),
        y1: Math.min(from.y, to.y),
        x2: Math.max(from.x, to.x),
        y2: Math.max(from.y, to.y),
      };
      return rectsOverlap(near, box) ? [{ from, to }] : [];
    });
    const nearDots = nodes.flatMap((other) => {
      if (other.id === node.id) return [];
      const half = 10 * scale * (dotScales.get(other.space) ?? 1);
      const box: Rect = {
        x1: other.x - half,
        y1: other.y - half,
        x2: other.x + half,
        y2: other.y + half,
      };
      return rectsOverlap(near, box) ? [box] : [];
    });

    let bestClash = false;
    let best = candidates[0]!;
    let bestPenalty = Infinity;
    let bestOverlaps = false;

    for (const c of candidates) {
      let penalty = c.bias;
      let overlaps = false;
      let clash = false;

      if (c.rect.x1 < 10 || c.rect.x2 > WIDTH - 10 || c.rect.y1 < 10 || c.rect.y2 > HEIGHT - 10) {
        penalty += 10000;
      }

      for (const { from, to } of nearEdges) {
        if (segmentIntersectsRect(from.x, from.y, to.x, to.y, c.rect, 4)) {
          penalty += 320;
        }
      }

      for (const dotRect of nearDots) {
        if (rectsOverlap(c.rect, dotRect, 2)) {
          penalty += 260;
          overlaps = true;
        }
      }

      for (const box of placed) {
        if (rectsOverlap(c.rect, box, 3)) {
          penalty += isCrowded ? 100_000 : 360;
          overlaps = true;
          clash = true;
        }
      }

      if (penalty < bestPenalty) {
        bestPenalty = penalty;
        best = c;
        bestOverlaps = overlaps;
        bestClash = clash;
      }
    }

    const left = namesLeft.get(node.space) ?? 0;
    const named = left > 0 && !bestClash;
    if (named) namesLeft.set(node.space, left - 1);
    if (named || !bestOverlaps) placed.push(best.rect);
    result.set(node.id, {
      x: best.x,
      y: best.y,
      anchor: best.anchor,
      rect: best.rect,
      overlaps: bestOverlaps,
      named,
    });
  }

  return result;
}

/**
 * Constrain a dragged node inside its space ring; if pushed past the inner wall,
 * nudge the space ring along while keeping the ring inside the canvas.
 */
export function constrainNodeDragToCluster(
  desiredX: number,
  desiredY: number,
  clusterCx: number,
  clusterCy: number,
  clusterRadius: number,
): { nodeX: number; nodeY: number; clusterCx: number; clusterCy: number } {
  const innerR = Math.max(8, clusterRadius - RING_WALL_PAD);
  const minCx = clusterRadius + 18;
  const maxCx = WIDTH - clusterRadius - 18;
  const minCy = clusterRadius + 34;
  const maxCy = HEIGHT - clusterRadius - 34;

  let nextCx = clusterCx;
  let nextCy = clusterCy;

  const vx = desiredX - nextCx;
  const vy = desiredY - nextCy;
  const dist = Math.hypot(vx, vy);

  if (dist > innerR) {
    const push = dist - innerR;
    nextCx = clamp(nextCx + (vx / dist) * push, minCx, maxCx);
    nextCy = clamp(nextCy + (vy / dist) * push, minCy, maxCy);
  }

  const nvx = desiredX - nextCx;
  const nvy = desiredY - nextCy;
  const ndist = Math.hypot(nvx, nvy);
  const nodeX = ndist > innerR ? nextCx + (nvx / ndist) * innerR : desiredX;
  const nodeY = ndist > innerR ? nextCy + (nvy / ndist) * innerR : desiredY;

  return { nodeX, nodeY, clusterCx: nextCx, clusterCy: nextCy };
}

function sameView(a: GraphView, b: GraphView): boolean {
  return a.k === b.k && a.x === b.x && a.y === b.y;
}

/** Keep the zoom between "whole graph" and MAX_ZOOM, and the visible area on the canvas. */
export function clampView(view: GraphView): GraphView {
  const k = clamp(view.k, 1, MAX_ZOOM);
  return {
    k,
    x: clamp(view.x, 0, WIDTH - WIDTH / k),
    y: clamp(view.y, 0, HEIGHT - HEIGHT / k),
  };
}

/** Zoom to `nextK` so the graph point (px, py) stays where it is on screen. */
export function zoomAboutPoint(view: GraphView, nextK: number, px: number, py: number): GraphView {
  const k = clamp(nextK, 1, MAX_ZOOM);
  const ratio = view.k / k;
  return clampView({ k, x: px - (px - view.x) * ratio, y: py - (py - view.y) * ratio });
}

/** Move the visible area by (dx, dy) graph units, stopping at the canvas edge. */
export function panView(view: GraphView, dx: number, dy: number): GraphView {
  return clampView({ k: view.k, x: view.x + dx, y: view.y + dy });
}

/**
 * Pan for a plain wheel or two-finger scroll. Returns null when the main
 * direction of the scroll has nowhere left to go, so the page scrolls instead
 * of the graph holding on to the gesture.
 */
export function wheelPan(view: GraphView, dx: number, dy: number): GraphView | null {
  const next = panView(view, dx, dy);
  const mainAxisMoved = Math.abs(dy) >= Math.abs(dx) ? next.y !== view.y : next.x !== view.x;
  return mainAxisMoved ? next : null;
}

/** Screen pixels per graph unit when the whole graph is shown in a box of this size. */
export function fitScale(boxWidth: number, boxHeight: number): number {
  return Math.min(boxWidth / WIDTH, boxHeight / HEIGHT);
}

/**
 * Convert a pointer position on screen into graph coordinates for a given view.
 * `box` is the SVG element's box on screen; the drawing is centred in it.
 */
export function screenToGraph(
  view: GraphView,
  box: ScreenBox,
  clientX: number,
  clientY: number,
): { x: number; y: number } {
  const scale = fitScale(box.width, box.height) * view.k;
  const visibleW = WIDTH / view.k;
  const visibleH = HEIGHT / view.k;
  return {
    x: view.x + visibleW / 2 + (clientX - box.left - box.width / 2) / scale,
    y: view.y + visibleH / 2 + (clientY - box.top - box.height / 2) / scale,
  };
}

/** Zoom multiplier for two fingers that were `startDistance` apart and are now `distance` apart. */
export function pinchScale(startDistance: number, distance: number): number {
  if (!(startDistance > 0) || !(distance > 0)) return 1;
  return distance / startDistance;
}

/** A wheel delta in pixels, whatever unit the browser reported it in. */
function wheelPixels(delta: number, deltaMode: number): number {
  return deltaMode === 1 ? delta * 16 : deltaMode === 2 ? delta * 400 : delta;
}

/**
 * Zoom multiplier for one wheel event. Trackpad pinches send many small
 * deltas, a mouse wheel sends a few large ones; the cap keeps one notch calm.
 */
export function wheelZoomFactor(deltaY: number, deltaMode = 0): number {
  return Math.exp(-clamp(wheelPixels(deltaY, deltaMode), -40, 40) * 0.01);
}

/**
 * How much labels, dots and strokes shrink in graph units at zoom `k`. On
 * screen they still grow, but only with the fourth root of the zoom, so
 * zooming in adds room between things.
 */
export function counterScale(k: number): number {
  return Math.pow(Math.max(k, 1), -0.75);
}

/**
 * The zoom level label slots are chosen for: the half-octave at or below `k`
 * (1, 1.41, 2, 2.83, 4). Slots are re-picked only when this changes, so labels
 * do not jump around during a continuous zoom.
 */
export function labelZoomStep(k: number): number {
  return Math.pow(2, Math.floor(Math.log2(Math.max(k, 1)) * 2 + 1e-9) / 2);
}

/**
 * The view a fraction `t` of the way from `from` to `to`. Interpolating 1/k
 * (the visible size) keeps a point that is fixed in both views fixed in between.
 */
export function interpolateView(from: GraphView, to: GraphView, t: number): GraphView {
  const visible = 1 / from.k + (1 / to.k - 1 / from.k) * t;
  return {
    k: 1 / visible,
    x: from.x + (to.x - from.x) * t,
    y: from.y + (to.y - from.y) * t,
  };
}

/** Graph coordinates of a pointer for `view`, which may be newer than what is on screen. */
function pointerToGraph(
  svg: SVGSVGElement,
  view: GraphView,
  clientX: number,
  clientY: number,
): { x: number; y: number } {
  const rect = svg.getBoundingClientRect();
  if (rect.width > 0 && rect.height > 0) return screenToGraph(view, rect, clientX, clientY);
  return { x: view.x + clientX / view.k, y: view.y + clientY / view.k };
}

/** Screen pixels per graph unit for the SVG as laid out now, at zoom `k`. */
function pixelsPerUnit(svg: SVGSVGElement, k: number): number {
  const rect = svg.getBoundingClientRect();
  return (fitScale(rect.width, rect.height) || 1) * k;
}

/** A link to the page of an engram or an artifact, or to a file itself. */
function ThingLink({
  space,
  thing,
  svg,
  ...props
}: { space: string; thing: GraphThing; svg?: boolean } & AnchorHTMLAttributes<HTMLAnchorElement>) {
  if (thing.kind === "engram") return <ResourceLink {...props} svg={svg} space={space} path={thing.path} />;
  const id = thing.path.slice(thing.path.indexOf("/") + 1);
  if (thing.kind === "artifact") return <Link {...props} to={artifactUrl(space, id)} />;
  return <a {...props} href={resourceApiUrl("files", space, id)} target="_blank" rel="noreferrer" />;
}

/** Say how many of each kind there are, without the kinds that are absent. */
function contentsOf(space: GraphSpace): string {
  const said = KINDS.flatMap((kind) => {
    const count = space.things.filter((thing) => thing.kind === kind).length;
    return count ? [`${count} ${count === 1 ? kind : `${kind}s`}`] : [];
  });
  return said.join(" · ") || "Nothing to draw";
}

const linksText = (links: number) => `${links} ${links === 1 ? "link" : "links"}`;

/** Convert client pointer coordinates into SVG viewBox coordinates. */
function clientToSvg(
  svg: SVGSVGElement,
  clientX: number,
  clientY: number,
  view: GraphView,
): { x: number; y: number } {
  const ctm = typeof svg.getScreenCTM === "function" ? svg.getScreenCTM() : null;
  if (ctm && ctm.a !== 0 && ctm.d !== 0) {
    return {
      x: (clientX - ctm.e) / ctm.a,
      y: (clientY - ctm.f) / ctm.d,
    };
  }
  return pointerToGraph(svg, view, clientX, clientY);
}

const NO_FILTERS = { search: "", space: "", minLinks: 0, usedLately: false };
const EVERY_KIND: ReadonlySet<ItemKind> = new Set(KINDS);
const ONLY_ENGRAMS: ReadonlySet<ItemKind> = new Set(["engram"]);

export function SpaceGraph({ index, extras = null }: { index: SpaceIndex[]; extras?: GraphExtras | null }) {
  const everything = useMemo(() => graphSpaces(index, extras), [index, extras]);
  // Where not everything fits, engrams go first: the rest starts switched off.
  const usualKinds = useMemo(
    () => (everything.some((space) => space.things.length > MAX_NODES_PER_SPACE) ? ONLY_ENGRAMS : EVERY_KIND),
    [everything],
  );
  const [chosenFilters, setFilters] = useState<Omit<GraphFilters, "kinds"> & { kinds: GraphFilters["kinds"] | null }>({
    ...NO_FILTERS,
    kinds: null,
  });
  const filters: GraphFilters = { ...chosenFilters, kinds: chosenFilters.kinds ?? usualKinds };
  const { search, kinds, space: onlySpace, minLinks, usedLately } = filters;
  const spaces = useMemo(
    () => keptSpaces(everything, { ...NO_FILTERS, kinds, space: onlySpace, minLinks }),
    [everything, kinds, onlySpace, minLinks],
  );
  const svgRef = useRef<SVGSVGElement | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef<DragState | null>(null);
  const suppressClickRef = useRef(false);

  const connections = useMemo(() => spaceConnections(index), [index]);
  const baseClusters = useMemo(() => layoutClusters(spaces), [spaces]);
  const baseGraph = useMemo(() => layoutThings(baseClusters), [baseClusters]);

  const baseClusterByAlias = useMemo(
    () => new Map(baseClusters.map((c) => [c.space.alias, c])),
    [baseClusters],
  );

  const dotScales = useMemo(
    () => new Map(baseClusters.map((c) => [c.space.alias, dotScaleOf(c)])),
    [baseClusters],
  );
  const crowded = useMemo(
    () =>
      new Set(
        spaces.filter((space) => space.things.length > RING_NODES).map((space) => space.alias),
      ),
    [spaces],
  );

  const [nodeOffsets, setNodeOffsets] = useState<Record<string, Offset>>({});
  const [clusterOffsets, setClusterOffsets] = useState<Record<string, Offset>>({});
  const clusterOffsetsRef = useRef(clusterOffsets);
  clusterOffsetsRef.current = clusterOffsets;

  const [draggingId, setDraggingId] = useState<string | null>(null);

  // Zoom and pan. The ref is always the newest view, so several wheel or
  // pointer events between two renders build on each other.
  const [view, setView] = useState<GraphView>(FIT_VIEW);
  const viewRef = useRef<GraphView>(FIT_VIEW);
  const [panning, setPanning] = useState(false);
  // Screen pixels per graph unit at rest. On a small screen names grow to stay readable.
  const [fit, setFit] = useState(1);
  const touchPointsRef = useRef(new Map<number, { x: number; y: number }>());
  const animationRef = useRef<{ frame: number; target: GraphView } | null>(null);
  const textBoost = fit < 0.95 ? Math.min(1.7, 1 / fit) : 1;
  const zoomScale = counterScale(view.k);
  const labelScale = zoomScale * textBoost;
  const labelStep = labelZoomStep(view.k);
  const slotScale = counterScale(labelStep) * textBoost;

  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [hoveredSpace, setHoveredSpace] = useState<string | null>(null);
  // What somebody chose stays lit, so its links and the bar below stay in reach.
  const [chosenId, setChosenId] = useState<string | null>(null);

  const hasCustomLayout =
    Object.keys(nodeOffsets).length > 0 || Object.keys(clusterOffsets).length > 0;

  const clusters = useMemo(
    () =>
      baseClusters.map((c) => {
        const off = clusterOffsets[c.space.alias];
        if (!off) return c;
        return {
          ...c,
          cx: clamp(c.cx + off.dx, c.radius + 18, WIDTH - c.radius - 18),
          cy: clamp(c.cy + off.dy, c.radius + 34, HEIGHT - c.radius - 34),
        };
      }),
    [baseClusters, clusterOffsets],
  );

  const { nodes, nodeMap } = useMemo(() => {
    const list: GraphNode[] = [];
    const map = new Map<string, GraphNode>();
    for (const n of baseGraph.nodes) {
      const baseC = baseClusterByAlias.get(n.space);
      const cOff = clusterOffsets[n.space];
      const nOff = nodeOffsets[n.id];
      const rawX = n.x + (cOff?.dx ?? 0) + (nOff?.dx ?? 0);
      const rawY = n.y + (cOff?.dy ?? 0) + (nOff?.dy ?? 0);
      let x = clamp(rawX, 22, WIDTH - 22);
      let y = clamp(rawY, 22, HEIGHT - 22);
      if (baseC) {
        const cx = clamp(baseC.cx + (cOff?.dx ?? 0), baseC.radius + 18, WIDTH - baseC.radius - 18);
        const cy = clamp(baseC.cy + (cOff?.dy ?? 0), baseC.radius + 34, HEIGHT - baseC.radius - 34);
        const innerR = Math.max(8, baseC.radius - RING_WALL_PAD);
        const dx = x - cx;
        const dy = y - cy;
        const d = Math.hypot(dx, dy);
        if (d > innerR) {
          x = cx + (dx / d) * innerR;
          y = cy + (dy / d) * innerR;
        }
      }
      const positioned: GraphNode = { ...n, x, y };
      list.push(positioned);
      map.set(positioned.id, positioned);
    }
    return { nodes: list, nodeMap: map };
  }, [baseGraph.nodes, baseClusterByAlias, clusterOffsets, nodeOffsets]);

  const edges = baseGraph.edges;

  const clusterLabels = useMemo(
    () =>
      new Map(
        clusters.map((c) => [c.space.alias, computeClusterLabel(c, clusters.length, labelScale)]),
      ),
    [clusters, labelScale],
  );

  // Freeze slot choices while dragging so stationary labels never jitter,
  // while applying each node's cached relative offset so dragged nodes' labels glide live.
  const cachedRelLabelsRef = useRef<Map<string, RelativeLabelPlacement>>(new Map());
  const labels = useMemo(() => {
    if (draggingId !== null && cachedRelLabelsRef.current.size > 0) {
      const live = new Map<string, LabelPlacement>();
      for (const node of nodes) {
        const rel = cachedRelLabelsRef.current.get(node.id);
        if (!rel) continue;
        const x = node.x + rel.relX;
        const y = node.y + rel.relY;
        live.set(node.id, {
          x,
          y,
          anchor: rel.anchor,
          rect: { x1: x, y1: y, x2: x, y2: y },
          overlaps: rel.overlaps,
          named: rel.named,
        });
      }
      return live;
    }
    const next = computeLabels(
      nodes,
      edges,
      nodeMap,
      clusters.map((c) => computeClusterLabel(c, clusters.length, slotScale).rect),
      slotScale,
      dotScales,
      crowded,
    );
    const relMap = new Map<string, RelativeLabelPlacement>();
    for (const node of nodes) {
      const placed = next.get(node.id);
      if (placed) {
        relMap.set(node.id, {
          relX: placed.x - node.x,
          relY: placed.y - node.y,
          anchor: placed.anchor,
          overlaps: placed.overlaps,
          named: placed.named,
        });
      }
    }
    cachedRelLabelsRef.current = relMap;
    return next;
  }, [nodes, edges, nodeMap, clusters, slotScale, draggingId, dotScales, crowded]);

  const activeNode = hoveredNodeId ? nodeMap.get(hoveredNodeId) ?? null : null;
  const activeSpace = activeNode?.space ?? hoveredSpace;

  const litNode = activeNode ?? (chosenId ? nodeMap.get(chosenId) ?? null : null);
  const litId = litNode?.id ?? null;
  const inspectedSpace = litNode ? null : (spaces.find((space) => space.alias === hoveredSpace) ?? null);

  const connectedNodeIds = useMemo(() => {
    if (!litId) return null;
    const set = new Set<string>([litId]);
    for (const edge of edges) {
      if (edge.from === litId) set.add(edge.to);
      if (edge.to === litId) set.add(edge.from);
    }
    return set;
  }, [litId, edges]);

  // Pointing at a thing in a crowded space names what it links to, and makes
  // room for that by hiding the other names.
  const pointedLabels = useMemo(() => {
    if (!connectedNodeIds || draggingId !== null || !litId) return null;
    if (![...connectedNodeIds].some((id) => crowded.has(nodeMap.get(id)?.space ?? ""))) return null;
    const linked = new Set([...connectedNodeIds].filter((id) => id !== litId));
    return computeLabels(
      nodes,
      edges,
      nodeMap,
      clusters.map((c) => computeClusterLabel(c, clusters.length, slotScale).rect),
      slotScale,
      dotScales,
      crowded,
      Infinity,
      linked,
    );
  }, [connectedNodeIds, litId, draggingId, nodes, edges, nodeMap, clusters, slotScale, dotScales, crowded]);

  // What a search found stays bright and gets its name; without a search, null.
  const found = useMemo(() => matching(spaces, { ...NO_FILTERS, kinds, search, usedLately }, extras?.used ?? []), [spaces, kinds, search, usedLately, extras]);
  const foundLabels = useMemo(
    () =>
      found &&
      computeLabels(
        nodes,
        edges,
        nodeMap,
        clusters.map((c) => computeClusterLabel(c, clusters.length, slotScale).rect),
        slotScale,
        dotScales,
        // Names of found things never lie over each other, in any space.
        new Set(clusters.map((c) => c.space.alias)),
        Infinity,
        found,
      ),
    [found, nodes, edges, nodeMap, clusters, slotScale, dotScales],
  );
  const foundNodes = found ? nodes.filter((node) => found.has(node.id)) : [];
  const notDrawn = (found?.size ?? 0) - foundNodes.length;

  const total = everything.reduce((sum, space) => sum + space.things.length, 0);
  const engrams = index.reduce((sum, space) => sum + space.engrams.length, 0);
  // Also those whose only link is with an engram that is not in the index.
  const loose = extras ? extras.loose + extras.artifacts.length + extras.files.length - (total - engrams) : 0;
  const kept = spaces.reduce((sum, space) => sum + space.things.length, 0);
  const crowdedOut = kept - nodes.length;
  const status = found
    ? `${foundNodes.length} of ${nodes.length} match${notDrawn > 0 ? `, ${notDrawn} not in the graph` : ""}`
    : `${nodes.length}${nodes.length < total ? ` of ${total}` : ""} shown${
        crowdedOut > 0 ? `, the ones with the most links` : ""
      }`;
  const filtered = Boolean(search || onlySpace || minLinks || usedLately || chosenFilters.kinds);
  const counts = Object.fromEntries(
    KINDS.map((kind) => [
      kind,
      everything
        .filter((space) => !onlySpace || space.alias === onlySpace)
        .reduce((sum, space) => sum + space.things.filter((thing) => thing.kind === kind).length, 0),
    ]),
  ) as Record<ItemKind, number>;

  function changeFilters(changed: Partial<GraphFilters>) {
    setFilters((now) => ({ ...now, ...changed }));
    setChosenId(null);
    if ("space" in changed || "kinds" in changed || "minLinks" in changed) startOver();
  }

  /** Another selection is another picture: show it whole, and with nothing moved. */
  function startOver() {
    moveView(FIT_VIEW);
    resetLayout();
  }

  function clearFilters() {
    setFilters({ ...NO_FILTERS, kinds: null });
    setChosenId(null);
    startOver();
    wrapRef.current?.querySelector<HTMLInputElement>("input[type=search]")?.focus();
  }

  /** Escape empties the search; Enter goes to the best-connected thing it found. */
  function handleSearchKey(event: React.KeyboardEvent) {
    if (event.key === "Escape") changeFilters({ search: "" });
    if (event.key !== "Enter") return;
    const best = foundNodes.reduce<GraphNode | null>(
      (most, node) => (most && most.degree >= node.degree ? most : node),
      null,
    );
    if (!best) return;
    // The dots are drawn in the order of `nodes`.
    svgRef.current?.querySelectorAll<SVGElement>(".graph-draggable")[nodes.indexOf(best)]?.focus();
  }

  const stopAnimation = useCallback(() => {
    if (!animationRef.current) return;
    cancelAnimationFrame(animationRef.current.frame);
    animationRef.current = null;
  }, []);

  /** Show `next` now. Returns false when it is the view already shown. */
  const moveView = useCallback(
    (next: GraphView): boolean => {
      stopAnimation();
      if (sameView(next, viewRef.current)) return false;
      viewRef.current = next;
      setView(next);
      return true;
    },
    [stopAnimation],
  );

  /** Glide to `target`, or jump there when the person asked for reduced motion. */
  const animateView = useCallback(
    (target: GraphView) => {
      const from = viewRef.current;
      const still =
        typeof window.matchMedia !== "function" ||
        window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      if (still || sameView(from, target)) {
        moveView(target);
        return;
      }
      stopAnimation();
      const startedAt = performance.now();
      const step = (now: number) => {
        const t = Math.min(1, (now - startedAt) / ZOOM_ANIMATION_MS);
        if (t >= 1) {
          moveView(target);
          return;
        }
        const next = interpolateView(from, target, 1 - Math.pow(1 - t, 3));
        viewRef.current = next;
        setView(next);
        animationRef.current = { frame: requestAnimationFrame(step), target };
      };
      animationRef.current = { frame: requestAnimationFrame(step), target };
    },
    [moveView, stopAnimation],
  );

  useEffect(() => stopAnimation, [stopAnimation]);

  useEffect(() => {
    const svg = svgRef.current;
    if (!svg || typeof ResizeObserver !== "function") return;
    const observer = new ResizeObserver(() => {
      const { width, height } = svg.getBoundingClientRect();
      setFit(fitScale(width, height) || 1);
    });
    observer.observe(svg);
    return () => observer.disconnect();
  }, []);

  // On a narrow screen the picture is wider than its box; one space stands in its middle.
  useEffect(() => {
    const box = svgRef.current?.parentElement;
    if (box && spaces.length === 1) box.scrollLeft = (box.scrollWidth - box.clientWidth) / 2;
  }, [spaces.length, onlySpace]);

  /** The graph point in the middle of what is visible (the box can be narrower than the graph). */
  const visibleCentre = useCallback((v: GraphView): { x: number; y: number } => {
    const svg = svgRef.current;
    const box = svg?.parentElement?.getBoundingClientRect();
    if (!svg || !box || box.width === 0) {
      return { x: v.x + WIDTH / v.k / 2, y: v.y + HEIGHT / v.k / 2 };
    }
    return pointerToGraph(svg, v, box.left + box.width / 2, box.top + box.height / 2);
  }, []);

  /** The view after zooming by `factor` around the middle of what is visible (buttons and keys). */
  const zoomBy = useCallback(
    (factor: number): GraphView => {
      const v = animationRef.current?.target ?? viewRef.current;
      const centre = visibleCentre(v);
      return zoomAboutPoint(v, v.k * factor, centre.x, centre.y);
    },
    [visibleCentre],
  );

  const handleKeyDown = useCallback(
    (event: React.KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key === "Escape") {
        setChosenId(null);
        setHoveredNodeId(null);
        setHoveredSpace(null);
      }
      const v = animationRef.current?.target ?? viewRef.current;
      const stepX = (WIDTH / v.k) * KEY_PAN_FRACTION;
      const stepY = (HEIGHT / v.k) * KEY_PAN_FRACTION;
      let next: GraphView;
      switch (event.key) {
        case "+":
        case "=":
          next = zoomBy(ZOOM_STEP);
          break;
        case "-":
          next = zoomBy(1 / ZOOM_STEP);
          break;
        case "0":
          next = FIT_VIEW;
          break;
        case "ArrowLeft":
          next = panView(v, -stepX, 0);
          break;
        case "ArrowRight":
          next = panView(v, stepX, 0);
          break;
        case "ArrowUp":
          next = panView(v, 0, -stepY);
          break;
        case "ArrowDown":
          next = panView(v, 0, stepY);
          break;
        default:
          return;
      }
      // Nothing to do (for example an arrow key at the edge): the page keeps the key.
      if (sameView(next, v)) return;
      event.preventDefault();
      animateView(next);
    },
    [animateView, zoomBy],
  );

  // Wheel and touch need listeners that may call preventDefault; React's are passive.
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const onWheel = (event: WheelEvent) => {
      const v = viewRef.current;
      if (event.ctrlKey || event.metaKey) {
        // A trackpad pinch (browsers send it as ctrl + wheel) or Ctrl/Cmd + wheel: zoom.
        event.preventDefault();
        if (dragRef.current) return;
        const p = pointerToGraph(svg, v, event.clientX, event.clientY);
        moveView(
          zoomAboutPoint(v, v.k * wheelZoomFactor(event.deltaY, event.deltaMode), p.x, p.y),
        );
        return;
      }
      // A plain wheel scrolls the page. Zoomed in, it pans the graph first and
      // goes back to the page once the graph is at its edge.
      if (v.k === 1) return;
      const unit = pixelsPerUnit(svg, v.k);
      const next = wheelPan(
        v,
        wheelPixels(event.deltaX, event.deltaMode) / unit,
        wheelPixels(event.deltaY, event.deltaMode) / unit,
      );
      if (!next) return;
      event.preventDefault();
      moveView(next);
    };
    // Two fingers are a pinch for the graph, not a page scroll or page zoom.
    const onTouch = (event: TouchEvent) => {
      if (event.touches.length >= 2 && event.cancelable) event.preventDefault();
    };
    svg.addEventListener("wheel", onWheel, { passive: false });
    svg.addEventListener("touchstart", onTouch, { passive: false });
    svg.addEventListener("touchmove", onTouch, { passive: false });
    return () => {
      svg.removeEventListener("wheel", onWheel);
      svg.removeEventListener("touchstart", onTouch);
      svg.removeEventListener("touchmove", onTouch);
    };
  }, [moveView]);

  const startPan = useCallback((event: React.PointerEvent) => {
    if (event.button !== 0 || touchPointsRef.current.size > 1) return;
    dragRef.current = {
      kind: "pan",
      pointerId: event.pointerId,
      startClientX: event.clientX,
      startClientY: event.clientY,
      startView: viewRef.current,
      startScrollLeft: svgRef.current?.parentElement?.scrollLeft ?? 0,
      moved: false,
    };
  }, []);

  /** Runs before any node or ring handler, to notice a second finger. */
  const trackTouchPoint = useCallback(
    (event: React.PointerEvent) => {
      if (event.pointerType !== "touch") {
        suppressClickRef.current = false;
        return;
      }
      const points = touchPointsRef.current;
      if (points.size === 0) suppressClickRef.current = false;
      points.set(event.pointerId, { x: event.clientX, y: event.clientY });
      if (points.size < 2) return;
      // Two fingers always pinch: drop whatever the first finger had started,
      // and do not open a thing when the fingers lift.
      stopAnimation();
      dragRef.current = null;
      setDraggingId(null);
      setPanning(false);
      suppressClickRef.current = true;
    },
    [stopAnimation],
  );

  const startNodeDrag = useCallback((event: React.PointerEvent, node: GraphNode) => {
    if (event.button !== 0 || !svgRef.current) return;
    event.stopPropagation();
    if (touchPointsRef.current.size > 1) return;
    const pt = clientToSvg(svgRef.current, event.clientX, event.clientY, viewRef.current);
    dragRef.current = {
      kind: "node",
      id: node.id,
      space: node.space,
      pointerId: event.pointerId,
      startSvgX: pt.x,
      startSvgY: pt.y,
      startNodeX: node.x,
      startNodeY: node.y,
      moved: false,
    };
    suppressClickRef.current = false;
    setHoveredNodeId(node.id);
    setHoveredSpace(node.space);
  }, []);

  const startClusterDrag = useCallback((event: React.PointerEvent, spaceAlias: string) => {
    if (event.button !== 0 || !svgRef.current) return;
    if (touchPointsRef.current.size > 1) return;
    // Zoomed in, a ring fills most of the view, so dragging it moves the view.
    if (viewRef.current.k > 1) {
      startPan(event);
      return;
    }
    const pt = clientToSvg(svgRef.current, event.clientX, event.clientY, viewRef.current);
    const cur = clusterOffsetsRef.current[spaceAlias] ?? { dx: 0, dy: 0 };
    dragRef.current = {
      kind: "cluster",
      space: spaceAlias,
      pointerId: event.pointerId,
      startSvgX: pt.x,
      startSvgY: pt.y,
      originDx: cur.dx,
      originDy: cur.dy,
      moved: false,
    };
    suppressClickRef.current = false;
    setHoveredSpace(spaceAlias);
  }, [startPan]);

  const handlePointerMove = useCallback(
    (event: React.PointerEvent<SVGSVGElement>) => {
      const points = touchPointsRef.current;
      if (svgRef.current && points.has(event.pointerId)) {
        const gesture = () => {
          const [a, b] = Array.from(points.values());
          return {
            distance: Math.hypot(a!.x - b!.x, a!.y - b!.y),
            midX: (a!.x + b!.x) / 2,
            midY: (a!.y + b!.y) / 2,
          };
        };
        const before = points.size === 2 ? gesture() : null;
        points.set(event.pointerId, { x: event.clientX, y: event.clientY });
        if (before) {
          // Pinch: zoom around the point between the fingers, and follow it.
          const after = gesture();
          const v = viewRef.current;
          const anchor = pointerToGraph(svgRef.current, v, before.midX, before.midY);
          const zoomed = zoomAboutPoint(
            v,
            v.k * pinchScale(before.distance, after.distance),
            anchor.x,
            anchor.y,
          );
          const unit = pixelsPerUnit(svgRef.current, zoomed.k);
          moveView(
            panView(zoomed, (before.midX - after.midX) / unit, (before.midY - after.midY) / unit),
          );
          return;
        }
      }

      const drag = dragRef.current;
      if (!drag || !svgRef.current) return;

      if (drag.kind === "pan") {
        const movedX = event.clientX - drag.startClientX;
        const movedY = event.clientY - drag.startClientY;
        if (!drag.moved && Math.hypot(movedX, movedY) < DRAG_THRESHOLD) return;
        if (!drag.moved) {
          drag.moved = true;
          setPanning(true);
          try {
            svgRef.current.setPointerCapture(drag.pointerId);
          } catch {
            // jsdom and older browsers ignore pointer capture
          }
        }
        const unit = pixelsPerUnit(svgRef.current, drag.startView.k);
        const next = panView(drag.startView, -movedX / unit, -movedY / unit);
        moveView(next);
        // On a narrow screen the graph is wider than its box. Past the edge of
        // the canvas the drag scrolls that box, so its hidden part stays reachable.
        const scroller = svgRef.current.parentElement;
        if (scroller) {
          const pastEdge = drag.startView.x - movedX / unit - next.x;
          scroller.scrollLeft = drag.startScrollLeft + pastEdge * unit;
        }
        return;
      }

      const pt = clientToSvg(svgRef.current, event.clientX, event.clientY, viewRef.current);
      const deltaX = pt.x - drag.startSvgX;
      const deltaY = pt.y - drag.startSvgY;
      if (!drag.moved && Math.hypot(deltaX, deltaY) < DRAG_THRESHOLD) return;

      if (!drag.moved) {
        drag.moved = true;
        suppressClickRef.current = true;
        setDraggingId(drag.kind === "node" ? drag.id : drag.space);
        // Capture pointer ONLY once a real drag begins, so simple clicks land on <Link>.
        try {
          svgRef.current.setPointerCapture(drag.pointerId);
        } catch {
          // jsdom and older browsers ignore pointer capture
        }
      }

      if (drag.kind === "cluster") {
        const nextOffset = { dx: drag.originDx + deltaX, dy: drag.originDy + deltaY };
        setClusterOffsets((prev) => ({ ...prev, [drag.space]: nextOffset }));
        return;
      }

      const baseC = baseClusterByAlias.get(drag.space);
      const baseN = baseGraph.nodeMap.get(drag.id);
      if (!baseC || !baseN) return;

      const curCOff = clusterOffsetsRef.current[drag.space] ?? { dx: 0, dy: 0 };
      const curCx = clamp(baseC.cx + curCOff.dx, baseC.radius + 18, WIDTH - baseC.radius - 18);
      const curCy = clamp(baseC.cy + curCOff.dy, baseC.radius + 34, HEIGHT - baseC.radius - 34);

      const constrained = constrainNodeDragToCluster(
        drag.startNodeX + deltaX,
        drag.startNodeY + deltaY,
        curCx,
        curCy,
        baseC.radius,
      );

      const nextClusterDx = constrained.clusterCx - baseC.cx;
      const nextClusterDy = constrained.clusterCy - baseC.cy;
      if (nextClusterDx !== curCOff.dx || nextClusterDy !== curCOff.dy) {
        setClusterOffsets((prev) => ({
          ...prev,
          [drag.space]: { dx: nextClusterDx, dy: nextClusterDy },
        }));
      }

      setNodeOffsets((prev) => ({
        ...prev,
        [drag.id]: {
          dx: constrained.nodeX - (baseN.x + nextClusterDx),
          dy: constrained.nodeY - (baseN.y + nextClusterDy),
        },
      }));
    },
    [baseClusterByAlias, baseGraph.nodeMap, moveView],
  );

  const endDrag = useCallback((event: React.PointerEvent<SVGSVGElement>) => {
    touchPointsRef.current.delete(event.pointerId);
    const drag = dragRef.current;
    // A click on an empty place, also inside a ring, lets go of what was chosen.
    const onLink = (event.target as Element).closest(".graph-node-link") !== null;
    if (event.type === "pointerup" && !onLink && !drag?.moved && !suppressClickRef.current) setChosenId(null);
    if (!drag) return;
    const wasMoved = drag.moved;
    dragRef.current = null;
    setDraggingId(null);
    setPanning(false);
    // A finger that lifts points at nothing any more, and no event says so.
    if (event.pointerType === "touch") {
      setHoveredNodeId(null);
      setHoveredSpace(null);
    }
    if (wasMoved && svgRef.current) {
      try {
        svgRef.current.releasePointerCapture(event.pointerId);
      } catch {
        // ignore
      }
    }
  }, []);

  const handleLinkClick = useCallback((event: React.MouseEvent) => {
    if (suppressClickRef.current) {
      event.preventDefault();
      suppressClickRef.current = false;
    }
  }, []);

  /**
   * The first click chooses a thing, the next one opens it. Enter opens at once:
   * it comes without a click count, and focus already shows the links.
   */
  function handleThingClick(event: React.MouseEvent, node: GraphNode) {
    handleLinkClick(event);
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey) return;
    if (event.detail === 0 || chosenId === node.id) return;
    event.preventDefault();
    setChosenId(node.id);
  }

  const resetLayout = useCallback(() => {
    setNodeOffsets({});
    setClusterOffsets({});
  }, []);

  // Pointing at one thing comes first, then a search, then pointing at a space.
  const isNodeDimmed = (node: GraphNode): boolean =>
    litId !== null
      ? !connectedNodeIds?.has(node.id)
      : found
        ? !found.has(node.id)
        : activeSpace !== null && activeSpace !== node.space;
  const isSpaceDimmed = (alias: string): boolean =>
    litId === null && activeSpace !== null && activeSpace !== alias && !found;

  const activePillLabel = activeNode
    ? shortLabel(activeNode.thing.title || activeNode.thing.path, 20)
    : null;

  return (
    <div className="graph-wrap" ref={wrapRef}>
      <GraphFilterBar
        filters={filters}
        counts={counts}
        spaces={everything.map((space) => space.alias)}
        status={status}
        onChange={changeFilters}
        onClear={filtered ? clearFilters : null}
        onSearchKey={handleSearchKey}
      />
      <div className="graph-stage">
      <div className="graph-scroll" onKeyDown={handleKeyDown}>
        <svg
          ref={svgRef}
          className={`space-graph ${draggingId || panning ? "dragging" : ""} ${
            view.k > 1 ? "zoomed" : ""
          }`}
          viewBox={`${view.x} ${view.y} ${WIDTH / view.k} ${HEIGHT / view.k}`}
          style={
            labelScale === 1 ? undefined : ({ "--graph-s": labelScale } as React.CSSProperties)
          }
          role="img"
          aria-labelledby="space-graph-title space-graph-desc"
          tabIndex={0}
          onPointerDownCapture={trackTouchPoint}
          onPointerDown={(e) => {
            // The empty background moves the view; nodes and rings handle their own drags.
            if (e.target === e.currentTarget && viewRef.current.k > 1) startPan(e);
          }}
          onPointerMove={handlePointerMove}
          onPointerUp={endDrag}
          onPointerCancel={endDrag}
        >
          <title id="space-graph-title">Memory graph</title>
          <desc id="space-graph-desc">
            Spaces are dashed rings with their engrams as circles, artifacts as
            diamonds and files as pages. Lines are links: solid for a link in a
            text, dashed for what something was made from or attached to. Drag
            anything inside its ring or push the ring to rearrange. Press plus
            or minus to zoom, 0 to fit the whole graph, and the arrow keys to move
            around when zoomed in.
          </desc>

          {/* 1. Space cluster rings */}
          {clusters.map((cluster) => {
            const isClusterActive = activeSpace === cluster.space.alias;
            const isDimmed = isSpaceDimmed(cluster.space.alias);
            return (
              <g
                key={cluster.space.alias}
                className={isDimmed ? "graph-dimmed" : ""}
                onMouseEnter={() => {
                  if (!dragRef.current) {
                    setHoveredSpace(cluster.space.alias);
                  }
                }}
                onMouseLeave={() => {
                  if (!dragRef.current) setHoveredSpace(null);
                }}
              >
                <circle
                  cx={cluster.cx}
                  cy={cluster.cy}
                  r={cluster.radius}
                  className={`graph-cluster-ring ${isClusterActive ? "active" : ""}`}
                  onPointerDown={(e) => startClusterDrag(e, cluster.space.alias)}
                />
              </g>
            );
          })}

          {/* 2. Straight wiki-link edges (non-interactive so they never flicker hover) */}
          <g aria-hidden="true" className="graph-edges">
            {edges.map((edge) => {
              const from = nodeMap.get(edge.from);
              const to = nodeMap.get(edge.to);
              if (!from || !to) return null;
              const isHighlighted =
                litId !== null
                  ? edge.from === litId || edge.to === litId
                  : found
                    ? found.has(edge.from) || found.has(edge.to)
                  : activeSpace !== null
                    ? from.space === activeSpace || to.space === activeSpace
                    : true;
              return (
                <line
                  key={edge.id}
                  x1={from.x}
                  y1={from.y}
                  x2={to.x}
                  y2={to.y}
                  className={`${edge.cross ? "graph-edge-cross" : "graph-edge-internal"} ${edge.made ? "graph-edge-made" : ""} ${
                    isHighlighted ? "" : "graph-dimmed"
                  } ${litId !== null && isHighlighted ? "graph-edge-lit" : ""}`}
                />
              );
            })}
          </g>

          {/* 3. Space cluster headers (rendered above edges, positioned outward) */}
          {clusters.map((cluster) => {
            const isClusterActive = activeSpace === cluster.space.alias;
            const isDimmed = isSpaceDimmed(cluster.space.alias);
            const pos = clusterLabels.get(cluster.space.alias)!;
            const total = cluster.space.things.length;

            return (
              <Link
                key={`label-${cluster.space.alias}`}
                to={`/s/${encodeURIComponent(cluster.space.alias)}`}
                className={`graph-node-link ${isDimmed ? "graph-dimmed" : ""}`}
                onClick={handleLinkClick}
                onMouseEnter={() => {
                  if (!dragRef.current) {
                    setHoveredSpace(cluster.space.alias);
                  }
                }}
                onMouseLeave={() => {
                  if (!dragRef.current) setHoveredSpace(null);
                }}
                onFocus={() => {
                  setHoveredSpace(cluster.space.alias);
                }}
                onBlur={() => setHoveredSpace(null)}
              >
                <text
                  x={pos.x}
                  y={pos.y}
                  textAnchor="middle"
                  className={`graph-cluster-label ${isClusterActive ? "active" : ""}`}
                >
                  {cluster.space.alias}
                </text>
                {total > MAX_NODES_PER_SPACE && (
                  <text
                    x={pos.x}
                    y={pos.y + 13 * labelScale}
                    textAnchor="middle"
                    className="graph-cluster-label graph-cluster-sub"
                  >
                    {MAX_NODES_PER_SPACE} best-connected of {total}
                  </text>
                )}
              </Link>
            );
          })}

          {/* 4. Engram nodes + collision-avoiding labels */}
          {nodes.map((node) => {
            const isSelected = litId === node.id;
            const isDimmed = isNodeDimmed(node);
            const dotScale = zoomScale * dotScales.get(node.space)!;
            const r = dotRadius(node.thing.links) * dotScale;

            return (
              <ThingLink
                svg
                key={node.id}
                space={node.space}
                thing={node.thing}
                className={`graph-node-link graph-draggable ${isDimmed ? "graph-dimmed" : ""}`}
                aria-label={`${node.thing.title}, ${node.thing.kind} in ${node.space}, ${linksText(node.thing.links)}`}
                aria-current={chosenId === node.id ? "true" : undefined}
                draggable={false}
                onPointerDown={(e) => startNodeDrag(e, node)}
                onClick={(e) => handleThingClick(e, node)}
                onMouseEnter={() => {
                  if (!dragRef.current) {
                    setHoveredNodeId(node.id);
                    setHoveredSpace(node.space);
                  }
                }}
                onMouseLeave={() => {
                  if (!dragRef.current) {
                    setHoveredNodeId(null);
                    setHoveredSpace(null);
                  }
                }}
                onFocus={() => {
                  setHoveredNodeId(node.id);
                  setHoveredSpace(node.space);
                }}
                onBlur={() => {
                  setHoveredNodeId(null);
                  setHoveredSpace(null);
                }}
              >
                <g transform={`translate(${node.x} ${node.y})`}>
                  <title>
                    {node.thing.kind === "engram" ? node.id : `${node.space}/${node.thing.title}`}
                  </title>
                  <circle r={14 * dotScale * (crowded.has(node.space) ? 1 : textBoost)} fill="transparent" />
                  {isSelected && <circle r={r + 5 * dotScale} className="graph-node-halo" />}
                  <KindShape kind={node.thing.kind} r={r} className="graph-node-dot" />
                </g>
              </ThingLink>
            );
          })}

          {/* 5. Names, above every dot so that no dot covers a name */}
          <g aria-hidden="true">
            {nodes.map((node) => {
              const searching = found !== null && litId === null;
              const placed = (searching ? foundLabels : (pointedLabels ?? labels))?.get(node.id);
              if (!placed || activeNode?.id === node.id) return null;
              // A name that found a free spot is shown. A crowded space keeps to a few until one zooms in.
              const foundRoom = !placed.overlaps && (labelStep > 1 || !crowded.has(node.space));
              const showLabel = placed.named || foundRoom || (!searching && connectedNodeIds?.has(node.id));
              if (!showLabel) return null;
              // Slots were picked for labelStep; in between, labels close in on their node.
              const labelFit = labelScale / slotScale;
              return (
                <text
                  key={node.id}
                  x={labelFit === 1 ? placed.x : node.x + (placed.x - node.x) * labelFit}
                  y={labelFit === 1 ? placed.y : node.y + (placed.y - node.y) * labelFit}
                  textAnchor={placed.anchor}
                  className={`graph-node-label ${isNodeDimmed(node) ? "graph-dimmed" : ""}`}
                >
                  {shortLabel(node.thing.title, 20)}
                </text>
              );
            })}
          </g>

          {/* 6. Raised active hover pill (always painted above all nodes) */}
          {activeNode && activePillLabel && (
            <g
              aria-hidden="true"
              className="graph-hover-pill"
              transform={
                `translate(${clamp(
                  activeNode.x,
                  view.x + (activePillLabel.length * 3.6 + 14) * labelScale,
                  view.x + WIDTH / view.k - (activePillLabel.length * 3.6 + 14) * labelScale,
                )} ${
                  activeNode.y - view.y < 42 * labelScale
                    ? activeNode.y + 24 * labelScale
                    : activeNode.y - 18 * labelScale
                })` + (labelScale === 1 ? "" : ` scale(${labelScale})`)
              }
            >
              <rect
                x={-(activePillLabel.length * 3.3 + 8)}
                y={-11}
                width={activePillLabel.length * 6.6 + 16}
                height={19}
                rx={3}
                className="graph-node-pill-bg"
              />
              <text y={2} textAnchor="middle" className="graph-node-pill-text">
                {activePillLabel}
              </text>
            </g>
          )}
        </svg>
      </div>
      {nodes.length === 0 && filtered && (
        <div className="graph-none">
          Nothing matches these filters.
          <button type="button" onClick={clearFilters}>Clear filters</button>
        </div>
      )}
      </div>

      {spaces.length > 0 && (
        <div className="graph-zoom">
          <div className="graph-zoom-buttons" role="group" aria-label="Zoom">
            <button
              type="button"
              aria-label="Zoom out"
              aria-disabled={view.k <= 1}
              onClick={() => animateView(zoomBy(1 / ZOOM_STEP))}
            >
              −
            </button>
            <button
              type="button"
              aria-label="Zoom in"
              aria-disabled={view.k >= MAX_ZOOM}
              onClick={() => animateView(zoomBy(ZOOM_STEP))}
            >
              +
            </button>
            <button
              type="button"
              title="Show the whole graph"
              aria-disabled={sameView(view, FIT_VIEW)}
              onClick={() => animateView(FIT_VIEW)}
            >
              Fit
            </button>
          </div>
          <span className="graph-zoom-hint">Pinch or Ctrl + scroll to zoom</span>
        </div>
      )}

      {spaces.length > 0 && (
        <div className="graph-inspector">
          <div className="graph-inspector-left">
            {litNode ? (
              <>
                <KindMark kind={litNode.thing.kind} />
                <span className="graph-inspector-title">{litNode.thing.title}</span>
                <span className="graph-inspector-meta">
                  {litNode.thing.kind} in {litNode.space}, {linksText(litNode.thing.links)}
                </span>
              </>
            ) : inspectedSpace ? (
              <>
                <span className="graph-inspector-title">{inspectedSpace.alias}</span>
                <span className="graph-inspector-meta">{contentsOf(inspectedSpace)}</span>
              </>
            ) : (
              <span className="graph-inspector-meta">Choose something to see what it is linked to.</span>
            )}
          </div>
          <div className="graph-inspector-actions">
            {hasCustomLayout && (
              <button type="button" onClick={resetLayout}>
                Reset layout
              </button>
            )}
            {litNode && (
              <ThingLink space={litNode.space} thing={litNode.thing} className="button">
                Open {litNode.thing.kind}
              </ThingLink>
            )}
          </div>
        </div>
      )}

      <div className="graph-key muted" aria-label="Legend">
        <span className="graph-key-item">
          <span className="graph-key-swatch" aria-hidden="true" />
          Link in the text
        </span>
        <span className="graph-key-item">
          <span className="graph-key-swatch graph-key-swatch-made" aria-hidden="true" />
          Made from, or attached to
        </span>
        <span className="graph-key-item">
          <span className="graph-key-swatch graph-key-swatch-cross" aria-hidden="true" />
          Link to another space
        </span>
        <span className="graph-key-item">Bigger means more links</span>
      </div>

      {loose > 0 && (
        <p className="graph-empty muted">
          {loose === 1
            ? "1 file or artifact has no links, so it isn't drawn."
            : `${loose} files and artifacts have no links, so they aren't drawn.`}
        </p>
      )}

      {connections.length > 0 && (
        <ul className="sr-only">
          {connections.map((connection) => (
            <li key={`${connection.source}-${connection.target}`}>
              {connection.source} references {connection.target}{" "}
              {connection.referenceCount}{" "}
              {connection.referenceCount === 1 ? "time" : "times"} from{" "}
              {connection.sourceEngramCount}{" "}
              {connection.sourceEngramCount === 1 ? "engram" : "engrams"}.
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
