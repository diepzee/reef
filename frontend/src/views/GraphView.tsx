/** Every engram, what is connected to it, and the links between them, drawn as a graph. */

import { useEffect, useRef, useState } from "react";

import { apiGet } from "../api";
import { SpaceGraph } from "../components/SpaceGraph";
import type { GraphExtras } from "../graphThings";
import { useIndex } from "../IndexProvider";

export default function GraphView() {
  const { index, error, refresh } = useIndex();
  // Undefined while it loads, null when it failed: then the engrams are still there.
  const [extras, setExtras] = useState<GraphExtras | null | undefined>(undefined);
  useEffect(() => {
    let stale = false;
    apiGet<GraphExtras>("/api/graph").then(
      (found) => !stale && setExtras(found),
      () => !stale && setExtras(null),
    );
    return () => {
      stale = true;
    };
  }, []);

  // An assistant may have written since the app was opened: take both as they are now.
  const hadIndex = useRef(index !== null);
  useEffect(() => {
    if (hadIndex.current) void refresh();
  }, [refresh]);

  return (
    <div>
      <div className="space-head">
        <h1>Graph</h1>
      </div>
      {error && <div className="notice">{error}</div>}
      {extras === null && <div className="notice">The files and artifacts could not be loaded, so you only see engrams.</div>}
      {!error && (index === null || extras === undefined) && <p className="muted">Loading…</p>}
      {index && extras !== undefined && index.spaces.length > 0 && <SpaceGraph index={index.spaces} extras={extras} />}
    </div>
  );
}
