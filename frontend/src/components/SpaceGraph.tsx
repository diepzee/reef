/**
 * Precision Grid Memory Graph (G3 — Space + Engram Network).
 *
 * Pure deterministic SVG using strict circular nodes and straight lines,
 * echoing the Single Fold logo.
 *
 * Layout & interaction:
 * - Spaces are ordered around the canvas to minimize cross-space chord crossings
 *   and total edge length.
 * - Engrams inside each space are oriented toward the spaces they link to.
 * - Cluster labels sit outward from the graph center; engram labels pick from
 *   8 candidate slots around each node to avoid crossing lines, other nodes,
 *   and other labels.
 * - Nodes and space clusters can be dragged smoothly with the pointer; clicking
 *   without dragging opens the engram or space.
 */

import { useCallback, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { spaceConnections } from "../spaceGraph";
import type { EngramMeta, SpaceIndex } from "../types";

interface EngramNode {
  id: string;
  space: string;
  engram: EngramMeta;
  x: number;
  y: number;
  hasCrossLink: boolean;
  degree: number;
}

interface GraphEdge {
  id: string;
  from: string;
  to: string;
  cross: boolean;
}

interface SpaceCluster {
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

interface Offset {
  dx: number;
  dy: number;
}

type DragState =
  | {
      kind: "node";
      id: string;
      space: string;
      startSvgX: number;
      startSvgY: number;
      originDx: number;
      originDy: number;
      moved: boolean;
    }
  | {
      kind: "cluster";
      space: string;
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
 * Compute undirected cross-space link weights between space indices.
 * Exported for testing.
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

  // Exact search fixing index 0 for up to 7 spaces ((n-1)! <= 720).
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

  // For larger graphs: 2-opt swap hill-climbing.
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

/** Deterministic cluster centres with generous edge margins for labels. */
function layoutClusters(spaces: SpaceIndex[]): SpaceCluster[] {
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
    // 2x2 layout keeps all 4 labels cleanly outside the center channel.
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

  const rx = count <= 6 ? 330 : 355;
  const ry = count <= 6 ? 172 : 184;
  const baseRadius = count <= 6 ? 86 : 70;
  const startAngle = count % 2 === 0 ? -Math.PI / 2 + Math.PI / count : -Math.PI / 2;
  return ordered.map((space, index) => {
    const angle = startAngle + (index * Math.PI * 2) / count;
    const sizeBoost = Math.min(14, Math.sqrt(space.engrams.length) * 3.5);
    return {
      space,
      cx: WIDTH / 2 + Math.cos(angle) * rx,
      cy: HEIGHT / 2 + Math.sin(angle) * ry,
      radius: Math.min(104, baseRadius + sizeBoost),
    };
  });
}

/**
 * Place engrams inside each space cluster, orienting linked engrams toward
 * the external clusters they connect to so cross-space lines stay short and clean.
 */
function layoutEngrams(clusters: SpaceCluster[]): {
  nodes: EngramNode[];
  edges: GraphEdge[];
  nodeMap: Map<string, EngramNode>;
} {
  const clusterByAlias = new Map(clusters.map((c) => [c.space.alias, c]));

  // Precompute cross-space pull vectors (including incoming references).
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

    // Sort engrams by desired pull angle so cross-linked nodes sit facing their targets.
    const enriched = shown.map((engram, originalIdx) => {
      const id = nodeKey(cluster.space.alias, engram.path);
      const pull = pullVectors.get(id);
      const desiredAngle =
        pull && (Math.abs(pull.vx) > 0.01 || Math.abs(pull.vy) > 0.01)
          ? Math.atan2(pull.vy, pull.vx)
          : null;
      return { engram, id, desiredAngle, pullCount: pull?.count ?? 0, originalIdx };
    });

    // Separate center node (if n > 5 and there is an unpulled node) from ring nodes.
    let centerItem: (typeof enriched)[number] | null = null;
    let ringItems = enriched;
    if (n > 5) {
      const unpulled = enriched.find((item) => item.desiredAngle === null);
      if (unpulled) {
        centerItem = unpulled;
        ringItems = enriched.filter((item) => item !== unpulled);
      }
    }

    // Order ring items: pulled items sorted by desired angle, with unpulled items interleaved evenly.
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
      // Slight offset toward its pull direction if it has one, otherwise dead center.
      const r = only.desiredAngle !== null ? cluster.radius * 0.22 : 0;
      const x = cluster.cx + (only.desiredAngle !== null ? Math.cos(only.desiredAngle) * r : 0);
      const y = cluster.cy + (only.desiredAngle !== null ? Math.sin(only.desiredAngle) * r : 0);
      const node: EngramNode = {
        id: only.id,
        space: cluster.space.alias,
        engram: only.engram,
        x,
        y,
        hasCrossLink: false,
        degree: 0,
      };
      nodes.push(node);
      nodeMap.set(node.id, node);
    } else if (ringCount > 1) {
      const ringCap = 8;
      // Pick the best starting rotation for ring 1 so pulled nodes align closely with desired angles.
      const ring1Count = Math.min(ringCap, ringCount);
      let bestOffsetAngle = -Math.PI / 2;
      if (pulled.length > 0) {
        let bestErr = Infinity;
        for (let step = 0; step < 36; step++) {
          const base = (step * Math.PI * 2) / 36;
          let err = 0;
          for (let i = 0; i < ring1Count; i++) {
            const item = orderedRing[i]!;
            if (item.desiredAngle === null) continue;
            const slotAngle = base + (i * Math.PI * 2) / ring1Count;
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

      orderedRing.forEach((item, idx) => {
        const ring = Math.floor(idx / ringCap) + 1;
        const idxInRing = idx % ringCap;
        const itemsInRing = Math.min(ringCap, ringCount - (ring - 1) * ringCap);
        const r =
          ring === 1
            ? cluster.radius * (ringCount <= 8 ? 0.56 : 0.48)
            : cluster.radius * 0.8;
        const angle =
          bestOffsetAngle +
          (ring - 1) * 0.4 +
          (idxInRing * Math.PI * 2) / Math.max(1, itemsInRing);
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

  // Place higher-degree (more constrained) nodes first.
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
      // Bottom
      {
        x: node.x,
        y: node.y + r + 13,
        anchor: "middle",
        rect: { x1: node.x - width / 2, y1: node.y + r + 2, x2: node.x + width / 2, y2: node.y + r + 2 + height },
        bias: 0,
      },
      // Top
      {
        x: node.x,
        y: node.y - r - 6,
        anchor: "middle",
        rect: { x1: node.x - width / 2, y1: node.y - r - 6 - height + 2, x2: node.x + width / 2, y2: node.y - r - 4 },
        bias: 2,
      },
      // Right
      {
        x: node.x + r + 7,
        y: node.y + 3.5,
        anchor: "start",
        rect: { x1: node.x + r + 6, y1: node.y - height / 2, x2: node.x + r + 6 + width, y2: node.y + height / 2 },
        bias: 3,
      },
      // Left
      {
        x: node.x - r - 7,
        y: node.y + 3.5,
        anchor: "end",
        rect: { x1: node.x - r - 6 - width, y1: node.y - height / 2, x2: node.x - r - 6, y2: node.y + height / 2 },
        bias: 3,
      },
      // Bottom-right
      {
        x: node.x + r + 5,
        y: node.y + r + 11,
        anchor: "start",
        rect: { x1: node.x + r + 4, y1: node.y + r, x2: node.x + r + 4 + width, y2: node.y + r + height },
        bias: 5,
      },
      // Bottom-left
      {
        x: node.x - r - 5,
        y: node.y + r + 11,
        anchor: "end",
        rect: { x1: node.x - r - 4 - width, y1: node.y + r, x2: node.x - r - 4, y2: node.y + r + height },
        bias: 5,
      },
      // Top-right
      {
        x: node.x + r + 5,
        y: node.y - r - 5,
        anchor: "start",
        rect: { x1: node.x + r + 4, y1: node.y - r - 5 - height + 2, x2: node.x + r + 4 + width, y2: node.y - r - 3 },
        bias: 6,
      },
      // Top-left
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

      // Keep inside SVG bounds.
      if (c.rect.x1 < 10 || c.rect.x2 > WIDTH - 10 || c.rect.y1 < 10 || c.rect.y2 > HEIGHT - 10) {
        penalty += 10000;
      }

      // Avoid crossing ANY edge (incident or passing through).
      for (const edge of edges) {
        const from = nodeMap.get(edge.from);
        const to = nodeMap.get(edge.to);
        if (!from || !to) continue;
        if (segmentIntersectsRect(from.x, from.y, to.x, to.y, c.rect, 4)) {
          penalty += 320;
        }
      }

      // Avoid overlapping other node dots.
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

      // Avoid overlapping already-placed labels (including cluster headers).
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

  const [nodeOffsets, setNodeOffsets] = useState<Record<string, Offset>>({});
  const [clusterOffsets, setClusterOffsets] = useState<Record<string, Offset>>({});
  const [draggingId, setDraggingId] = useState<string | null>(null);

  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [hoveredSpace, setHoveredSpace] = useState<string | null>(null);

  const hasCustomLayout =
    Object.keys(nodeOffsets).length > 0 || Object.keys(clusterOffsets).length > 0;

  // Apply interactive drag offsets onto deterministic base positions.
  const clusters = useMemo(
    () =>
      baseClusters.map((c) => {
        const off = clusterOffsets[c.space.alias];
        if (!off) return c;
        return {
          ...c,
          cx: clamp(c.cx + off.dx, c.radius + 18, WIDTH - c.radius - 18),
          cy: clamp(c.cy + off.dy, c.radius + 32, HEIGHT - c.radius - 32),
        };
      }),
    [baseClusters, clusterOffsets],
  );

  const { nodes, nodeMap } = useMemo(() => {
    const list: EngramNode[] = [];
    const map = new Map<string, EngramNode>();
    for (const n of baseGraph.nodes) {
      const cOff = clusterOffsets[n.space];
      const nOff = nodeOffsets[n.id];
      const x = clamp(n.x + (cOff?.dx ?? 0) + (nOff?.dx ?? 0), 22, WIDTH - 22);
      const y = clamp(n.y + (cOff?.dy ?? 0) + (nOff?.dy ?? 0), 22, HEIGHT - 22);
      const positioned: EngramNode = { ...n, x, y };
      list.push(positioned);
      map.set(positioned.id, positioned);
    }
    return { nodes: list, nodeMap: map };
  }, [baseGraph.nodes, clusterOffsets, nodeOffsets]);

  const edges = baseGraph.edges;

  const clusterLabels = useMemo(
    () =>
      new Map(
        clusters.map((c) => [c.space.alias, computeClusterLabel(c, clusters.length)]),
      ),
    [clusters],
  );

  const engramLabels = useMemo(
    () =>
      computeEngramLabels(
        nodes,
        edges,
        nodeMap,
        Array.from(clusterLabels.values()).map((l) => l.rect),
      ),
    [nodes, edges, nodeMap, clusterLabels],
  );

  const activeNode = hoveredNodeId ? nodeMap.get(hoveredNodeId) ?? null : null;
  const activeSpace = activeNode?.space ?? hoveredSpace;

  const connectedNodeIds = useMemo(() => {
    if (!hoveredNodeId) return null;
    const set = new Set<string>([hoveredNodeId]);
    for (const edge of edges) {
      if (edge.from === hoveredNodeId) set.add(edge.to);
      if (edge.to === hoveredNodeId) set.add(edge.from);
    }
    return set;
  }, [hoveredNodeId, edges]);

  const inspectedSpace = activeSpace
    ? spaces.find((s) => s.alias === activeSpace) ?? null
    : null;

  const startNodeDrag = useCallback(
    (event: React.PointerEvent, node: EngramNode) => {
      if (event.button !== 0 || !svgRef.current) return;
      event.stopPropagation();
      const pt = clientToSvg(svgRef.current, event.clientX, event.clientY);
      const cur = nodeOffsets[node.id] ?? { dx: 0, dy: 0 };
      dragRef.current = {
        kind: "node",
        id: node.id,
        space: node.space,
        startSvgX: pt.x,
        startSvgY: pt.y,
        originDx: cur.dx,
        originDy: cur.dy,
        moved: false,
      };
      suppressClickRef.current = false;
      setHoveredNodeId(node.id);
      setHoveredSpace(node.space);
      try {
        svgRef.current.setPointerCapture(event.pointerId);
      } catch {
        // jsdom and some older browsers ignore pointer capture
      }
    },
    [nodeOffsets],
  );

  const startClusterDrag = useCallback(
    (event: React.PointerEvent, spaceAlias: string) => {
      if (event.button !== 0 || !svgRef.current) return;
      const pt = clientToSvg(svgRef.current, event.clientX, event.clientY);
      const cur = clusterOffsets[spaceAlias] ?? { dx: 0, dy: 0 };
      dragRef.current = {
        kind: "cluster",
        space: spaceAlias,
        startSvgX: pt.x,
        startSvgY: pt.y,
        originDx: cur.dx,
        originDy: cur.dy,
        moved: false,
      };
      suppressClickRef.current = false;
      setHoveredSpace(spaceAlias);
      try {
        svgRef.current.setPointerCapture(event.pointerId);
      } catch {
        // ignore if unsupported
      }
    },
    [clusterOffsets],
  );

  const handlePointerMove = useCallback((event: React.PointerEvent<SVGSVGElement>) => {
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
    }

    const nextOffset = { dx: drag.originDx + deltaX, dy: drag.originDy + deltaY };
    if (drag.kind === "node") {
      setNodeOffsets((prev) => ({ ...prev, [drag.id]: nextOffset }));
    } else {
      setClusterOffsets((prev) => ({ ...prev, [drag.space]: nextOffset }));
    }
  }, []);

  const endDrag = useCallback((event: React.PointerEvent<SVGSVGElement>) => {
    const drag = dragRef.current;
    if (!drag) return;
    dragRef.current = null;
    setDraggingId(null);
    if (svgRef.current) {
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
            node or space ring to rearrange.
          </desc>

          {/* 1. Space cluster rings (draggable to move whole space) */}
          {clusters.map((cluster) => {
            const isClusterActive = activeSpace === cluster.space.alias;
            const isDimmed = activeSpace !== null && !isClusterActive;
            return (
              <g
                key={cluster.space.alias}
                className={isDimmed ? "graph-dimmed" : ""}
                onMouseEnter={() => {
                  if (!dragRef.current) setHoveredSpace(cluster.space.alias);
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

          {/* 2. Straight wiki-link edges */}
          <g aria-hidden="true">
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
                  }`}
                />
              );
            })}
          </g>

          {/* 3. Space cluster headers (rendered above edges, positioned outward) */}
          {clusters.map((cluster) => {
            const isClusterActive = activeSpace === cluster.space.alias;
            const isDimmed = activeSpace !== null && !isClusterActive;
            const pos = clusterLabels.get(cluster.space.alias)!;
            return (
              <Link
                key={`label-${cluster.space.alias}`}
                to={`/s/${cluster.space.alias}`}
                className={`graph-node-link ${isDimmed ? "graph-dimmed" : ""}`}
                onClick={handleLinkClick}
                onMouseEnter={() => {
                  if (!dragRef.current) setHoveredSpace(cluster.space.alias);
                }}
                onMouseLeave={() => {
                  if (!dragRef.current) setHoveredSpace(null);
                }}
                onFocus={() => setHoveredSpace(cluster.space.alias)}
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
                  {cluster.space.engrams.length}{" "}
                  {cluster.space.engrams.length === 1 ? "engram" : "engrams"}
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
            const showLabel = isSelected || isNeighbor || isInActiveSpace || nodes.length <= 18;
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
                    {node.space}/{node.engram.path}
                  </title>
                  {/* Generous invisible hit area for effortless grabbing */}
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
                {isSelected ? (
                  <g
                    transform={`translate(${clamp(node.x, label.length * 3.6 + 14, WIDTH - label.length * 3.6 - 14)} ${
                      node.y < 42 ? node.y + 24 : node.y - 18
                    })`}
                  >
                    <rect
                      x={-(label.length * 3.3 + 8)}
                      y={-11}
                      width={label.length * 6.6 + 16}
                      height={19}
                      rx={3}
                      className="graph-node-pill-bg"
                    />
                    <text y={2} textAnchor="middle" className="graph-node-pill-text">
                      {label}
                    </text>
                  </g>
                ) : (
                  showLabel &&
                  placed && (
                    <text
                      x={placed.x}
                      y={placed.y}
                      textAnchor={placed.anchor}
                      className="graph-node-label"
                    >
                      {label}
                    </text>
                  )
                )}
              </Link>
            );
          })}
        </svg>
      </div>

      {spaces.length > 0 && (
        <div className="graph-inspector">
          {inspectedSpace ? (
            <>
              <div className="graph-inspector-left">
                <span className="graph-inspector-space">{inspectedSpace.alias}</span>
                {activeNode ? (
                  <>
                    <span className="graph-inspector-title">
                      {activeNode.engram.title || activeNode.engram.path}
                    </span>
                    <span className="graph-inspector-meta">
                      v{activeNode.engram.version} · {activeNode.degree}{" "}
                      {activeNode.degree === 1 ? "link" : "links"}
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
                {activeNode && (
                  <Link
                    to={`/s/${activeNode.space}/engram/${activeNode.engram.path}`}
                    className="button"
                  >
                    Open engram →
                  </Link>
                )}
              </div>
            </>
          ) : (
            <>
              <div className="graph-inspector-left">
                <span className="graph-inspector-meta">
                  Drag any node or space ring to rearrange. Click to open.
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

      <p className="graph-key muted">
        Lines follow <code>[[wiki links]]</code>. Cobalt lines mark cross-space{" "}
        <code>[[space:engram.md]]</code> references.
      </p>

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
