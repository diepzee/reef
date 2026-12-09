/**
 * Precision Grid Memory Graph (G3 — Space + Engram Network).
 *
 * Pure deterministic SVG using strict circular nodes and straight lines,
 * echoing the Single Fold logo. Each space is drawn as a subtle dashed
 * cluster holding its engrams; intra-space wiki links are neutral gray and
 * cross-space `[[space:engram]]` links are highlighted in cobalt.
 */

import { useMemo, useState } from "react";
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

const WIDTH = 960;
const HEIGHT = 560;
const MAX_NODES_PER_SPACE = 24;

function nodeKey(space: string, path: string): string {
  return `${space}\u0000${path}`;
}

function shortLabel(text: string, limit = 18): string {
  return text.length > limit ? `${text.slice(0, limit - 1)}…` : text;
}

/** Deterministic cluster centres around an ellipse, tuned for 1–8+ spaces. */
function layoutClusters(spaces: SpaceIndex[]): SpaceCluster[] {
  const count = spaces.length;
  if (count === 0) return [];
  if (count === 1) {
    return [{ space: spaces[0]!, cx: WIDTH / 2, cy: HEIGHT / 2, radius: 155 }];
  }
  if (count === 2) {
    return [
      { space: spaces[0]!, cx: 295, cy: HEIGHT / 2, radius: 130 },
      { space: spaces[1]!, cx: 665, cy: HEIGHT / 2, radius: 130 },
    ];
  }
  const rx = count <= 4 ? 290 : 330;
  const ry = count <= 4 ? 150 : 170;
  const baseRadius = count <= 4 ? 108 : count <= 6 ? 90 : 74;
  return spaces.map((space, index) => {
    const angle = -Math.PI / 2 + (index * Math.PI * 2) / count;
    const sizeBoost = Math.min(18, Math.sqrt(space.engrams.length) * 4);
    return {
      space,
      cx: WIDTH / 2 + Math.cos(angle) * rx,
      cy: HEIGHT / 2 + Math.sin(angle) * ry,
      radius: Math.min(126, baseRadius + sizeBoost),
    };
  });
}

/** Deterministic concentric placement of engrams inside a space cluster. */
function layoutEngrams(clusters: SpaceCluster[]): {
  nodes: EngramNode[];
  edges: GraphEdge[];
  nodeMap: Map<string, EngramNode>;
} {
  const nodes: EngramNode[] = [];
  const nodeMap = new Map<string, EngramNode>();

  for (const cluster of clusters) {
    const shown = cluster.space.engrams.slice(0, MAX_NODES_PER_SPACE);
    const n = shown.length;
    shown.forEach((engram, i) => {
      let x = cluster.cx;
      let y = cluster.cy;
      if (n > 1) {
        const ringCap = 7;
        const ring = i === 0 && n > 4 ? 0 : Math.floor((i - (n > 4 ? 1 : 0)) / ringCap) + 1;
        if (ring > 0) {
          const offset = n > 4 ? 1 : 0;
          const idxInRing = (i - offset) % ringCap;
          const itemsInRing = Math.min(ringCap, n - offset - (ring - 1) * ringCap);
          const r =
            ring === 1
              ? cluster.radius * (n <= 8 ? 0.56 : 0.44)
              : cluster.radius * 0.78;
          const angle =
            -Math.PI / 2 +
            (ring - 1) * 0.45 +
            (idxInRing * Math.PI * 2) / Math.max(1, itemsInRing);
          x = cluster.cx + Math.cos(angle) * r;
          y = cluster.cy + Math.sin(angle) * r;
        }
      }
      const id = nodeKey(cluster.space.alias, engram.path);
      const node: EngramNode = {
        id,
        space: cluster.space.alias,
        engram,
        x,
        y,
        hasCrossLink: false,
        degree: 0,
      };
      nodes.push(node);
      nodeMap.set(id, node);
    });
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

export function SpaceGraph({ spaces }: { spaces: SpaceIndex[] }) {
  const connections = useMemo(() => spaceConnections(spaces), [spaces]);
  const clusters = useMemo(() => layoutClusters(spaces), [spaces]);
  const { nodes, edges, nodeMap } = useMemo(() => layoutEngrams(clusters), [clusters]);

  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [hoveredSpace, setHoveredSpace] = useState<string | null>(null);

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

  return (
    <div className="graph-wrap">
      <div className="graph-scroll">
        <svg
          className="space-graph"
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          role="img"
          aria-labelledby="space-graph-title space-graph-desc"
        >
          <title id="space-graph-title">Memory graph</title>
          <desc id="space-graph-desc">
            Spaces are dashed clusters containing their engrams as circular nodes.
            Straight lines show wiki references within and across spaces.
          </desc>

          {/* Space clusters */}
          {clusters.map((cluster) => {
            const isClusterActive = activeSpace === cluster.space.alias;
            const isDimmed = activeSpace !== null && !isClusterActive;
            const labelY = Math.max(24, cluster.cy - cluster.radius - 12);
            return (
              <g
                key={cluster.space.alias}
                className={isDimmed ? "graph-dimmed" : ""}
                onMouseEnter={() => setHoveredSpace(cluster.space.alias)}
                onMouseLeave={() => setHoveredSpace(null)}
              >
                <circle
                  cx={cluster.cx}
                  cy={cluster.cy}
                  r={cluster.radius}
                  className={`graph-cluster-ring ${isClusterActive ? "active" : ""}`}
                />
                <Link
                  to={`/s/${cluster.space.alias}`}
                  className="graph-node-link"
                  onFocus={() => setHoveredSpace(cluster.space.alias)}
                  onBlur={() => setHoveredSpace(null)}
                >
                  <text
                    x={cluster.cx}
                    y={labelY}
                    textAnchor="middle"
                    className={`graph-cluster-label ${isClusterActive ? "active" : ""}`}
                  >
                    {cluster.space.alias}
                  </text>
                  <text
                    x={cluster.cx}
                    y={labelY + 14}
                    textAnchor="middle"
                    className="graph-cluster-label"
                    style={{ fontSize: "9.5px", opacity: 0.7 }}
                  >
                    {cluster.space.engrams.length}{" "}
                    {cluster.space.engrams.length === 1 ? "engram" : "engrams"}
                  </text>
                </Link>
              </g>
            );
          })}

          {/* Straight wiki-link edges */}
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

          {/* Engram nodes */}
          {nodes.map((node) => {
            const isSelected = hoveredNodeId === node.id;
            const isInActiveSpace = activeSpace === node.space;
            const isNeighbor = connectedNodeIds?.has(node.id) ?? false;
            const isDimmed =
              hoveredNodeId !== null
                ? !isNeighbor
                : activeSpace !== null && !isInActiveSpace;
            const r = Math.min(7.5, 4.8 + Math.min(node.degree, 4) * 0.6);
            const showLabel = isSelected || isNeighbor || isInActiveSpace || nodes.length <= 16;
            const label = shortLabel(node.engram.title || node.engram.path, 20);

            return (
              <Link
                key={node.id}
                to={`/s/${node.space}/engram/${node.engram.path}`}
                className={`graph-node-link ${isDimmed ? "graph-dimmed" : ""}`}
                onMouseEnter={() => {
                  setHoveredNodeId(node.id);
                  setHoveredSpace(node.space);
                }}
                onMouseLeave={() => {
                  setHoveredNodeId(null);
                  setHoveredSpace(null);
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
                  {isSelected ? (
                    <g transform="translate(0 -18)">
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
                    showLabel && (
                      <text y={r + 12} textAnchor="middle" className="graph-node-label">
                        {label}
                      </text>
                    )
                  )}
                </g>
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
            <div className="graph-inspector-left">
              <span className="graph-inspector-meta">
                Hover or focus a space or engram to inspect links. Click any node to open it.
              </span>
            </div>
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
