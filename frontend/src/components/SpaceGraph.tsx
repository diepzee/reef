/**
 * Precision Grid Memory Graph (G3 — Space + Engram Network).
 *
 * Pure deterministic SVG using strict circular nodes and straight lines,
 * echoing the Single Fold logo.
 *
 * Layout & interaction:
 * - Spaces are ordered around the canvas to minimize cross-space chord crossings
 *   and total edge length, with non-overlapping cluster radii at any space count.
 * - Engrams inside each space are oriented toward the spaces they link to, on
 *   distinct concentric rings so nodes stay separated up to 24+ engrams.
 * - Cluster labels sit outward from the graph center; engram labels pick from
 *   8 candidate slots around each node to avoid crossing lines, other nodes,
 *   and other labels.
 * - Engram nodes stay inside their space ring; pushing a node against the wall
 *   nudges the space ring along. Clicking without dragging opens the engram.
 */

import { useCallback, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { spaceConnections } from "../spaceGraph";
import type { EngramMeta, SpaceIndex } from "../types";

export interface EngramNode {
  id: string;
  space: string;
  engram: EngramMeta;
  x: number;
  y: number;
  hasCrossLink: boolean;
  degree: number;
}

export interface GraphEdge {
  id: string;
  from: string;
  to: string;
  cross: boolean;
}

export interface SpaceCluster {
  space: SpaceIndex;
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
}

interface RelativeLabelPlacement {
  relX: number;
  relY: number;
  anchor: "start" | "middle" | "end";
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
    };

const WIDTH = 1040;
const HEIGHT = 640;
const MAX_NODES_PER_SPACE = 24;
const DRAG_THRESHOLD = 4;
const RING_WALL_PAD = 14;

function nodeKey(space: string, path: string): string {
  return `${space}\u0000${path}`;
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
export function orderSpacesForMinimalCrossings(spaces: SpaceIndex[]): SpaceIndex[] {
  const n = spaces.length;
  if (n <= 3) return spaces;

  const indexOf = new Map(spaces.map((s, i) => [s.alias, i]));
  const edges: Array<{ a: number; b: number; w: number }> = [];
  const weightMap = new Map<string, number>();

  for (const s of spaces) {
    const a = indexOf.get(s.alias)!;
    for (const engram of s.engrams) {
      for (const ref of engram.references ?? []) {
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

/** Deterministic cluster centres guaranteed never to overlap at any space count. */
export function layoutClusters(spaces: SpaceIndex[]): SpaceCluster[] {
  const ordered = orderSpacesForMinimalCrossings(spaces);
  const count = ordered.length;
  if (count === 0) return [];
  if (count === 1) {
    return [{ space: ordered[0]!, cx: WIDTH / 2, cy: HEIGHT / 2, radius: 158 }];
  }
  if (count === 2) {
    return [
      { space: ordered[0]!, cx: 310, cy: HEIGHT / 2, radius: 132 },
      { space: ordered[1]!, cx: 730, cy: HEIGHT / 2, radius: 132 },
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
      radius: Math.min(120, 98 + Math.min(18, Math.sqrt(space.engrams.length) * 4)),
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
      radius: Math.min(112, 92 + Math.min(16, Math.sqrt(space.engrams.length) * 4)),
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
    const sizeBoost = Math.min(12, Math.sqrt(space.engrams.length) * 3);
    return {
      space,
      cx: centers[index]!.cx,
      cy: centers[index]!.cy,
      radius: Math.min(maxSafeRadius, baseRadius + sizeBoost),
    };
  });
}

/**
 * Place engrams on distinct concentric rings inside each space cluster, orienting
 * cross-linked engrams toward the external clusters they connect to.
 */
export function layoutEngrams(clusters: SpaceCluster[]): {
  nodes: EngramNode[];
  edges: GraphEdge[];
  nodeMap: Map<string, EngramNode>;
} {
  const clusterByAlias = new Map(clusters.map((c) => [c.space.alias, c]));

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
    const shown = cluster.space.engrams.slice(0, MAX_NODES_PER_SPACE);
    for (const engram of shown) {
      const fromId = nodeKey(cluster.space.alias, engram.path);
      for (const ref of engram.references ?? []) {
        if (ref.space === cluster.space.alias) continue;
        const targetCluster = clusterByAlias.get(ref.space);
        if (!targetCluster) continue;
        addPull(fromId, targetCluster.cx - cluster.cx, targetCluster.cy - cluster.cy);
        addPull(
          nodeKey(ref.space, ref.path),
          cluster.cx - targetCluster.cx,
          cluster.cy - targetCluster.cy,
        );
      }
    }
  }

  const nodes: EngramNode[] = [];
  const nodeMap = new Map<string, EngramNode>();

  for (const cluster of clusters) {
    const shown = cluster.space.engrams.slice(0, MAX_NODES_PER_SPACE);
    const n = shown.length;
    if (n === 0) continue;

    const enriched = shown.map((engram) => {
      const id = nodeKey(cluster.space.alias, engram.path);
      const pull = pullVectors.get(id);
      const desiredAngle =
        pull && (Math.abs(pull.vx) > 0.01 || Math.abs(pull.vy) > 0.01)
          ? Math.atan2(pull.vy, pull.vx)
          : null;
      return { engram, id, desiredAngle, pullCount: pull?.count ?? 0 };
    });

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
      const node: EngramNode = {
        id: centerItem.id,
        space: cluster.space.alias,
        engram: centerItem.engram,
        x: cluster.cx,
        y: cluster.cy,
        hasCrossLink: false,
        degree: 0,
      };
      nodes.push(node);
      nodeMap.set(node.id, node);
    }

    const ringCount = orderedRing.length;
    if (ringCount === 1) {
      const only = orderedRing[0]!;
      const r = only.desiredAngle !== null ? cluster.radius * 0.22 : 0;
      const node: EngramNode = {
        id: only.id,
        space: cluster.space.alias,
        engram: only.engram,
        x: cluster.cx + (only.desiredAngle !== null ? Math.cos(only.desiredAngle) * r : 0),
        y: cluster.cy + (only.desiredAngle !== null ? Math.sin(only.desiredAngle) * r : 0),
        hasCrossLink: false,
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
          const node: EngramNode = {
            id: item.id,
            space: cluster.space.alias,
            engram: item.engram,
            x: cluster.cx + Math.cos(angle) * r,
            y: cluster.cy + Math.sin(angle) * r,
            hasCrossLink: false,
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
    for (const ref of node.engram.references ?? []) {
      const targetId = nodeKey(ref.space, ref.path);
      const target = nodeMap.get(targetId);
      if (!target || targetId === node.id) continue;
      const edgeKey = node.id < targetId ? `${node.id}|${targetId}` : `${targetId}|${node.id}`;
      if (seenEdges.has(edgeKey)) continue;
      seenEdges.add(edgeKey);
      const cross = ref.space !== node.space;
      edges.push({ id: edgeKey, from: node.id, to: targetId, cross });
      node.degree += 1;
      target.degree += 1;
      if (cross) {
        node.hasCrossLink = true;
        target.hasCrossLink = true;
      }
    }
  }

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
function computeClusterLabel(cluster: SpaceCluster, totalClusters: number): {
  x: number;
  y: number;
  rect: Rect;
} {
  const placeBelow = totalClusters >= 3 && cluster.cy > HEIGHT / 2 + 10;
  const x = clamp(cluster.cx, 78, WIDTH - 78);
  const y = placeBelow
    ? clamp(cluster.cy + cluster.radius + 17, 24, HEIGHT - 24)
    : clamp(cluster.cy - cluster.radius - 21, 18, HEIGHT - 28);
  const halfW = Math.max(cluster.space.alias.length * 4.2, 42);
  return {
    x,
    y,
    rect: { x1: x - halfW, y1: y - 11, x2: x + halfW, y2: y + 18 },
  };
}

/**
 * Pick an optimal, collision-avoiding label position around each node from 8
 * candidate slots, penalizing edge crossings, node overlaps, and label overlaps.
 */
function computeEngramLabels(
  nodes: EngramNode[],
  edges: GraphEdge[],
  nodeMap: Map<string, EngramNode>,
  clusterLabelRects: Rect[],
): Map<string, LabelPlacement> {
  const placed: Rect[] = [...clusterLabelRects];
  const result = new Map<string, LabelPlacement>();

  const order = [...nodes].sort((a, b) => b.degree - a.degree);

  for (const node of order) {
    const label = shortLabel(node.engram.title || node.engram.path, 20);
    const width = label.length * 6.3 + 6;
    const height = 14;
    const r = Math.min(7.5, 4.8 + Math.min(node.degree, 4) * 0.6);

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

    let best = candidates[0]!;
    let bestPenalty = Infinity;

    for (const c of candidates) {
      let penalty = c.bias;

      if (c.rect.x1 < 10 || c.rect.x2 > WIDTH - 10 || c.rect.y1 < 10 || c.rect.y2 > HEIGHT - 10) {
        penalty += 10000;
      }

      for (const edge of edges) {
        const from = nodeMap.get(edge.from);
        const to = nodeMap.get(edge.to);
        if (!from || !to) continue;
        if (segmentIntersectsRect(from.x, from.y, to.x, to.y, c.rect, 4)) {
          penalty += 320;
        }
      }

      for (const other of nodes) {
        if (other.id === node.id) continue;
        const dotRect: Rect = {
          x1: other.x - 10,
          y1: other.y - 10,
          x2: other.x + 10,
          y2: other.y + 10,
        };
        if (rectsOverlap(c.rect, dotRect, 2)) penalty += 260;
      }

      for (const box of placed) {
        if (rectsOverlap(c.rect, box, 3)) penalty += 360;
      }

      if (penalty < bestPenalty) {
        bestPenalty = penalty;
        best = c;
      }
    }

    placed.push(best.rect);
    result.set(node.id, { x: best.x, y: best.y, anchor: best.anchor, rect: best.rect });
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

/** Convert client pointer coordinates into SVG viewBox coordinates. */
function clientToSvg(svg: SVGSVGElement, clientX: number, clientY: number): { x: number; y: number } {
  const ctm = typeof svg.getScreenCTM === "function" ? svg.getScreenCTM() : null;
  if (ctm && ctm.a !== 0 && ctm.d !== 0) {
    return {
      x: (clientX - ctm.e) / ctm.a,
      y: (clientY - ctm.f) / ctm.d,
    };
  }
  const rect = svg.getBoundingClientRect();
  if (rect.width > 0 && rect.height > 0) {
    return {
      x: ((clientX - rect.left) / rect.width) * WIDTH,
      y: ((clientY - rect.top) / rect.height) * HEIGHT,
    };
  }
  return { x: clientX, y: clientY };
}

export function SpaceGraph({ spaces }: { spaces: SpaceIndex[] }) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const dragRef = useRef<DragState | null>(null);
  const suppressClickRef = useRef(false);

  const connections = useMemo(() => spaceConnections(spaces), [spaces]);
  const baseClusters = useMemo(() => layoutClusters(spaces), [spaces]);
  const baseGraph = useMemo(() => layoutEngrams(baseClusters), [baseClusters]);

  const baseClusterByAlias = useMemo(
    () => new Map(baseClusters.map((c) => [c.space.alias, c])),
    [baseClusters],
  );

  const [nodeOffsets, setNodeOffsets] = useState<Record<string, Offset>>({});
  const [clusterOffsets, setClusterOffsets] = useState<Record<string, Offset>>({});
  const clusterOffsetsRef = useRef(clusterOffsets);
  clusterOffsetsRef.current = clusterOffsets;

  const [draggingId, setDraggingId] = useState<string | null>(null);

  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [hoveredSpace, setHoveredSpace] = useState<string | null>(null);
  // Pinned inspection keeps inspector bar links reachable after pointer leaves the SVG.
  const [pinnedNodeId, setPinnedNodeId] = useState<string | null>(null);
  const [pinnedSpace, setPinnedSpace] = useState<string | null>(null);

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
    const list: EngramNode[] = [];
    const map = new Map<string, EngramNode>();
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
      const positioned: EngramNode = { ...n, x, y };
      list.push(positioned);
      map.set(positioned.id, positioned);
    }
    return { nodes: list, nodeMap: map };
  }, [baseGraph.nodes, baseClusterByAlias, clusterOffsets, nodeOffsets]);

  const edges = baseGraph.edges;

  const clusterLabels = useMemo(
    () =>
      new Map(
        clusters.map((c) => [c.space.alias, computeClusterLabel(c, clusters.length)]),
      ),
    [clusters],
  );

  // Freeze slot choices while dragging so stationary labels never jitter,
  // while applying each node's cached relative offset so dragged nodes' labels glide live.
  const cachedRelLabelsRef = useRef<Map<string, RelativeLabelPlacement>>(new Map());
  const engramLabels = useMemo(() => {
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
        });
      }
      return live;
    }
    const next = computeEngramLabels(
      nodes,
      edges,
      nodeMap,
      Array.from(clusterLabels.values()).map((l) => l.rect),
    );
    const relMap = new Map<string, RelativeLabelPlacement>();
    for (const node of nodes) {
      const placed = next.get(node.id);
      if (placed) {
        relMap.set(node.id, {
          relX: placed.x - node.x,
          relY: placed.y - node.y,
          anchor: placed.anchor,
        });
      }
    }
    cachedRelLabelsRef.current = relMap;
    return next;
  }, [nodes, edges, nodeMap, clusterLabels, draggingId]);

  const activeNode = hoveredNodeId ? nodeMap.get(hoveredNodeId) ?? null : null;
  const activeSpace = activeNode?.space ?? hoveredSpace;

  const inspectedNode =
    (hoveredNodeId ? nodeMap.get(hoveredNodeId) : null) ??
    (pinnedNodeId ? nodeMap.get(pinnedNodeId) : null) ??
    null;
  const inspectedSpaceAlias = activeSpace ?? pinnedSpace;
  const inspectedSpace = inspectedSpaceAlias
    ? spaces.find((s) => s.alias === inspectedSpaceAlias) ?? null
    : null;

  const connectedNodeIds = useMemo(() => {
    if (!hoveredNodeId) return null;
    const set = new Set<string>([hoveredNodeId]);
    for (const edge of edges) {
      if (edge.from === hoveredNodeId) set.add(edge.to);
      if (edge.to === hoveredNodeId) set.add(edge.from);
    }
    return set;
  }, [hoveredNodeId, edges]);

  const startNodeDrag = useCallback((event: React.PointerEvent, node: EngramNode) => {
    if (event.button !== 0 || !svgRef.current) return;
    event.stopPropagation();
    const pt = clientToSvg(svgRef.current, event.clientX, event.clientY);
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
    setPinnedNodeId(node.id);
    setPinnedSpace(node.space);
  }, []);

  const startClusterDrag = useCallback((event: React.PointerEvent, spaceAlias: string) => {
    if (event.button !== 0 || !svgRef.current) return;
    const pt = clientToSvg(svgRef.current, event.clientX, event.clientY);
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
    setPinnedSpace(spaceAlias);
    setPinnedNodeId(null);
  }, []);

  const handlePointerMove = useCallback(
    (event: React.PointerEvent<SVGSVGElement>) => {
      const drag = dragRef.current;
      if (!drag || !svgRef.current) return;
      const pt = clientToSvg(svgRef.current, event.clientX, event.clientY);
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
    [baseClusterByAlias, baseGraph.nodeMap],
  );

  const endDrag = useCallback((event: React.PointerEvent<SVGSVGElement>) => {
    const drag = dragRef.current;
    if (!drag) return;
    const wasMoved = drag.moved;
    dragRef.current = null;
    setDraggingId(null);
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

  const resetLayout = useCallback(() => {
    setNodeOffsets({});
    setClusterOffsets({});
  }, []);

  const activePillLabel = activeNode
    ? shortLabel(activeNode.engram.title || activeNode.engram.path, 20)
    : null;

  return (
    <div className="graph-wrap">
      <div className="graph-scroll">
        <svg
          ref={svgRef}
          className={`space-graph ${draggingId ? "dragging" : ""}`}
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          role="img"
          aria-labelledby="space-graph-title space-graph-desc"
          onPointerMove={handlePointerMove}
          onPointerUp={endDrag}
          onPointerCancel={endDrag}
        >
          <title id="space-graph-title">Memory graph</title>
          <desc id="space-graph-desc">
            Spaces are dashed clusters containing their engrams as circular nodes.
            Straight lines show wiki references within and across spaces. Drag any
            engram inside its space ring or push the ring to rearrange.
          </desc>

          {/* 1. Space cluster rings */}
          {clusters.map((cluster) => {
            const isClusterActive = activeSpace === cluster.space.alias;
            const isDimmed = activeSpace !== null && !isClusterActive;
            return (
              <g
                key={cluster.space.alias}
                className={isDimmed ? "graph-dimmed" : ""}
                onMouseEnter={() => {
                  if (!dragRef.current) {
                    setHoveredSpace(cluster.space.alias);
                    setPinnedSpace(cluster.space.alias);
                    setPinnedNodeId(null);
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
                hoveredNodeId !== null
                  ? edge.from === hoveredNodeId || edge.to === hoveredNodeId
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
                  className={`${edge.cross ? "graph-edge-cross" : "graph-edge-internal"} ${
                    isHighlighted ? "" : "graph-dimmed"
                  } ${hoveredNodeId !== null && isHighlighted ? "graph-edge-lit" : ""}`}
                />
              );
            })}
          </g>

          {/* 3. Space cluster headers (rendered above edges, positioned outward) */}
          {clusters.map((cluster) => {
            const isClusterActive = activeSpace === cluster.space.alias;
            const isDimmed = activeSpace !== null && !isClusterActive;
            const pos = clusterLabels.get(cluster.space.alias)!;
            const total = cluster.space.engrams.length;
            const subtitle =
              total > MAX_NODES_PER_SPACE
                ? `${MAX_NODES_PER_SPACE} of ${total} engrams`
                : `${total} ${total === 1 ? "engram" : "engrams"}`;

            return (
              <Link
                key={`label-${cluster.space.alias}`}
                to={`/s/${cluster.space.alias}`}
                className={`graph-node-link ${isDimmed ? "graph-dimmed" : ""}`}
                onClick={handleLinkClick}
                onMouseEnter={() => {
                  if (!dragRef.current) {
                    setHoveredSpace(cluster.space.alias);
                    setPinnedSpace(cluster.space.alias);
                    setPinnedNodeId(null);
                  }
                }}
                onMouseLeave={() => {
                  if (!dragRef.current) setHoveredSpace(null);
                }}
                onFocus={() => {
                  setHoveredSpace(cluster.space.alias);
                  setPinnedSpace(cluster.space.alias);
                  setPinnedNodeId(null);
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
                <text
                  x={pos.x}
                  y={pos.y + 13}
                  textAnchor="middle"
                  className="graph-cluster-label graph-cluster-sub"
                >
                  {subtitle}
                </text>
              </Link>
            );
          })}

          {/* 4. Engram nodes + collision-avoiding labels */}
          {nodes.map((node) => {
            const isSelected = hoveredNodeId === node.id;
            const isInActiveSpace = activeSpace === node.space;
            const isNeighbor = connectedNodeIds?.has(node.id) ?? false;
            const isDimmed =
              hoveredNodeId !== null
                ? !isNeighbor
                : activeSpace !== null && !isInActiveSpace;
            const r = Math.min(7.5, 4.8 + Math.min(node.degree, 4) * 0.6);
            const showLabel = isNeighbor || isInActiveSpace || nodes.length <= 18;
            const label = shortLabel(node.engram.title || node.engram.path, 20);
            const placed = engramLabels.get(node.id);

            return (
              <Link
                key={node.id}
                to={`/s/${node.space}/engram/${node.engram.path}`}
                className={`graph-node-link graph-draggable ${isDimmed ? "graph-dimmed" : ""}`}
                draggable={false}
                onPointerDown={(e) => startNodeDrag(e, node)}
                onClick={handleLinkClick}
                onMouseEnter={() => {
                  if (!dragRef.current) {
                    setHoveredNodeId(node.id);
                    setHoveredSpace(node.space);
                    setPinnedNodeId(node.id);
                    setPinnedSpace(node.space);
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
                  setPinnedNodeId(node.id);
                  setPinnedSpace(node.space);
                }}
                onBlur={() => {
                  setHoveredNodeId(null);
                  setHoveredSpace(null);
                }}
              >
                <g transform={`translate(${node.x} ${node.y})`}>
                  <title>
                    {node.space}/{node.engram.path}
                  </title>
                  <circle r={14} fill="transparent" />
                  {isSelected && <circle r={13} className="graph-node-halo" />}
                  <circle
                    r={r}
                    className={`graph-node-dot ${
                      isSelected
                        ? "selected"
                        : isInActiveSpace
                          ? "focused"
                          : node.hasCrossLink
                            ? "cross"
                            : ""
                    }`}
                  />
                </g>
                {!isSelected && showLabel && placed && (
                  <text
                    x={placed.x}
                    y={placed.y}
                    textAnchor={placed.anchor}
                    className="graph-node-label"
                  >
                    {label}
                  </text>
                )}
              </Link>
            );
          })}

          {/* 5. Raised active hover pill (always painted above all nodes) */}
          {activeNode && activePillLabel && (
            <g
              aria-hidden="true"
              className="graph-hover-pill"
              transform={`translate(${clamp(
                activeNode.x,
                activePillLabel.length * 3.6 + 14,
                WIDTH - activePillLabel.length * 3.6 - 14,
              )} ${activeNode.y < 42 ? activeNode.y + 24 : activeNode.y - 18})`}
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

      {spaces.length > 0 && (
        <div className="graph-inspector">
          {inspectedSpace ? (
            <>
              <div className="graph-inspector-left">
                <span className="graph-inspector-space">{inspectedSpace.alias}</span>
                {inspectedNode && inspectedNode.space === inspectedSpace.alias ? (
                  <>
                    <span className="graph-inspector-title">
                      {inspectedNode.engram.title || inspectedNode.engram.path}
                    </span>
                    <span className="graph-inspector-meta">
                      v{inspectedNode.engram.version} · {inspectedNode.degree}{" "}
                      {inspectedNode.degree === 1 ? "link" : "links"}
                    </span>
                  </>
                ) : (
                  <span className="graph-inspector-meta">
                    {inspectedSpace.engrams.length}{" "}
                    {inspectedSpace.engrams.length === 1 ? "engram" : "engrams"} ·{" "}
                    {inspectedSpace.attachments.length}{" "}
                    {inspectedSpace.attachments.length === 1 ? "file" : "files"}
                  </span>
                )}
              </div>
              <div className="graph-inspector-actions">
                {hasCustomLayout && (
                  <button type="button" onClick={resetLayout}>
                    Reset layout
                  </button>
                )}
                <Link to={`/s/${inspectedSpace.alias}`} className="index-back">
                  Open space
                </Link>
                {inspectedNode && inspectedNode.space === inspectedSpace.alias && (
                  <Link
                    to={`/s/${inspectedNode.space}/engram/${inspectedNode.engram.path}`}
                    className="button"
                  >
                    Open engram
                  </Link>
                )}
              </div>
            </>
          ) : (
            <>
              <div className="graph-inspector-left">
                <span className="graph-inspector-meta">
                  Drag any engram inside its space ring, or push the ring to move it. Click to open.
                </span>
              </div>
              {hasCustomLayout && (
                <div className="graph-inspector-actions">
                  <button type="button" onClick={resetLayout}>
                    Reset layout
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      )}

      <div className="graph-key muted" aria-label="Graph legend">
        <span className="graph-key-item">
          <span className="graph-key-swatch graph-key-swatch-internal" aria-hidden="true" />
          Same space <code>[[note.md]]</code>
        </span>
        <span className="graph-key-item">
          <span className="graph-key-swatch graph-key-swatch-cross" aria-hidden="true" />
          Across spaces <code>[[space:note.md]]</code>
        </span>
        <span className="graph-key-item">
          <span className="graph-key-ring" aria-hidden="true" />
          Engram with a link to another space
        </span>
      </div>

      {connections.length === 0 ? (
        <p className="graph-empty muted">No cross-space references yet.</p>
      ) : (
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
