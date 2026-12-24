/**
 * Safe artifact preview shared by the signed-in artifact page, the "Shared
 * with you" page, and the public `/a` share page.
 *
 * Keeps SVG as a data-URL image, Markdown through DOMPurify with remote images
 * turned into links, and `html` / `mermaid` / `react` inside the locked
 * `ArtifactFrame`. Depends on no signed-in router or API code so the public
 * share bundle stays small and free of session logic.
 */

import { useState, type MouseEvent } from "react";

import { isFrameKind, svgImage } from "../artifactSvg";
import { renderMarkdown, wikiLinkClickTarget } from "../markdown";
import { ArtifactFrame } from "./ArtifactFrame";

export interface ArtifactPreviewProps {
  kind: string;
  source: string;
  title: string;
  description: string;
  /** Space alias for in-app engram/file links; leave empty on shared pages. */
  space?: string;
  viewOrigin: string | null;
  fullWindow?: boolean;
  /** Per-artifact-and-version freeze-guard key; omit on public link pages. */
  guardKey?: string;
  onWikiNavigate?: (to: string) => void;
}

export function ArtifactPreview({
  kind,
  source,
  title,
  description,
  space = "",
  viewOrigin,
  fullWindow = false,
  guardKey,
  onWikiNavigate,
}: ArtifactPreviewProps) {
  const [broken, setBroken] = useState(false);

  function follow(event: MouseEvent<HTMLElement>) {
    if (!onWikiNavigate) return;
    const to = wikiLinkClickTarget(event);
    if (to === null) return;
    event.preventDefault();
    onWikiNavigate(to);
  }

  if (kind === "markdown") {
    return (
      <div
        className="page-body artifact-document"
        onClick={onWikiNavigate ? follow : undefined}
        // Safe: renderMarkdown runs it through DOMPurify.
        dangerouslySetInnerHTML={{ __html: renderMarkdown(source, space, true) }}
      />
    );
  }
  if (isFrameKind(kind) && viewOrigin !== null) {
    return (
      <ArtifactFrame
        viewOrigin={viewOrigin}
        kind={kind}
        source={source}
        title={title}
        fullWindow={fullWindow}
        guardKey={guardKey}
      />
    );
  }
  if (broken) {
    return <p className="disclosure">This image cannot be shown. Its source may hold a mistake.</p>;
  }
  return (
    <div className="artifact-image">
      <img src={svgImage(source)} alt={description} onError={() => setBroken(true)} />
    </div>
  );
}
