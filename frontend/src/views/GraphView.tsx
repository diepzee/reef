/** Every engram and the links between them, drawn as a graph. */

import { SpaceGraph } from "../components/SpaceGraph";
import { useIndex } from "../IndexProvider";

export default function GraphView() {
  const { index, error } = useIndex();
  return (
    <div>
      <div className="space-head">
        <h1>Graph</h1>
      </div>
      {error && <div className="notice">{error}</div>}
      {!error && index === null && <p className="muted">Loading…</p>}
      {index && index.spaces.length > 0 && <SpaceGraph spaces={index.spaces} />}
    </div>
  );
}
