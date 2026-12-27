/** Above the graph: a search, and what to show. */

import type { KeyboardEvent } from "react";

import { KINDS, type GraphFilters } from "../graphThings";
import type { ItemKind } from "../useItems";

const KIND_NAMES: Record<ItemKind, string> = { engram: "Engrams", artifact: "Artifacts", file: "Files" };
const LINKS = [0, 1, 2, 5];

/** The outline that stands for a kind, around (0, 0): a circle, a diamond or a page. */
export function KindShape({ kind, r, className }: { kind: ItemKind; r: number; className: string }) {
  const name = `${className} ${className}-${kind}`;
  if (kind === "engram") return <circle r={r} className={name} />;
  const d =
    kind === "artifact"
      ? `M0 ${-r * 1.15}L${r * 1.15} 0L0 ${r * 1.15}L${-r * 1.15} 0Z`
      : `M${-r * 0.8} ${-r}H${r * 0.15}L${r * 0.8} ${-r * 0.35}V${r}H${-r * 0.8}Z`;
  return <path d={d} className={name} />;
}

export function KindMark({ kind, size = 14 }: { kind: ItemKind; size?: number }) {
  return (
    <svg className="graph-mark" width={size} height={size} viewBox="-8 -8 16 16" aria-hidden="true">
      <KindShape kind={kind} r={5.5} className="graph-node-dot" />
    </svg>
  );
}

export function GraphFilterBar({
  filters,
  counts,
  spaces,
  status,
  onChange,
  onClear,
  onSearchKey,
}: {
  filters: GraphFilters;
  /** How many of each kind there are in the chosen space, or in all. */
  counts: Record<ItemKind, number>;
  spaces: string[];
  status: string;
  onChange: (changed: Partial<GraphFilters>) => void;
  /** Take all filters off; null when none is on. */
  onClear: (() => void) | null;
  onSearchKey: (event: KeyboardEvent) => void;
}) {
  const { search, kinds, space, minLinks, usedLately } = filters;
  const flip = (kind: ItemKind) => {
    const next = new Set(kinds);
    if (!next.delete(kind)) next.add(kind);
    onChange({ kinds: next });
  };
  return (
    <div className="graph-filters">
      <div className="graph-find">
        <input
          type="search"
          aria-label="Find in the graph"
          placeholder="Find in the graph"
          value={search}
          onChange={(event) => onChange({ search: event.target.value })}
          onKeyDown={onSearchKey}
        />
        <div className="graph-kinds" role="group" aria-label="Show">
          {KINDS.map((kind) => (
            <button key={kind} type="button" className="graph-toggle" aria-pressed={kinds.has(kind)} onClick={() => flip(kind)}>
              <KindMark kind={kind} />
              {KIND_NAMES[kind]} <span className="graph-count">{counts[kind]}</span>
            </button>
          ))}
        </div>
        <select aria-label="Space" value={space} onChange={(event) => onChange({ space: event.target.value })}>
          <option value="">All spaces</option>
          {spaces.map((alias) => (
            <option key={alias}>{alias}</option>
          ))}
        </select>
        <select
          aria-label="Number of links"
          value={minLinks}
          onChange={(event) => onChange({ minLinks: Number(event.target.value) })}
        >
          {LINKS.map((least) => (
            <option key={least} value={least}>
              {least ? `${least}+ links` : "Any links"}
            </option>
          ))}
        </select>
        <button
          type="button"
          className="graph-toggle graph-used"
          aria-pressed={usedLately}
          title="By you and your assistant. Only you see this."
          onClick={() => onChange({ usedLately: !usedLately })}
        >
          Used lately
        </button>
      </div>
      <div className="graph-sum">
        <span role="status">{status}</span>
        {onClear && (
          <button type="button" className="graph-clear" onClick={onClear}>
            Clear filters
          </button>
        )}
      </div>
    </div>
  );
}
