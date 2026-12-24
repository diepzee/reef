/**
 * Safe artifact preview shared by the signed-in artifact page, the "Shared
 * with you" page, and the public `/a` share page.
 *
 * Keeps SVG as a data-URL image, Markdown through DOMPurify with remote images
 * turned into links, and `html` / `mermaid` / `react` inside the locked
 * `ArtifactFrame`. Depends on no signed-in router or API code so the public
 * share bundle stays small and free of session logic.
 */

import { useMemo, useState, type MouseEvent } from "react";

import type { StorageBridge } from "../artifactStorage";
import { isFrameKind, svgImage } from "../artifactSvg";
import { slugify } from "../engramOutline";
import { renderMarkdown, wikiLinkClickTarget } from "../markdown";
import { ArtifactFrame } from "./ArtifactFrame";
import { SheetPreview } from "./SheetPreview";
import { SlidesPreview } from "./SlidesPreview";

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
  /** True when this version keeps data: opens `/frame/data` with no outside CDN sites. */
  keepsData?: boolean;
  /** True when `reef:show` bridges `window.storage` calls to the app. */
  dataEnabled?: boolean;
  /** App-side bridge answering validated `reef:storage` calls. */
  storageBridge?: StorageBridge;
  /** Incrementing counter to force a fresh `reef:show` (e.g. after erasing data). */
  showResetKey?: number;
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
  keepsData = false,
  dataEnabled = false,
  storageBridge,
  showResetKey = 0,
  onWikiNavigate,
}: ArtifactPreviewProps) {
  const [broken, setBroken] = useState(false);
  const markdownHtml = useMemo(
    () => (kind === "markdown" ? { __html: renderMarkdown(source, space, true) } : null),
    [kind, source, space],
  );

  function follow(event: MouseEvent<HTMLElement>) {
    // A link within the document jumps by itself: the page's own `#` holds the
    // token of a public link, so it must not change.
    const href = (event.target as Element).closest("a")?.getAttribute("href");
    if (href?.startsWith("#")) {
      event.preventDefault();
      let part = href.slice(1);
      try {
        part = decodeURIComponent(part);
      } catch {
        // Not encoded text; use it as written.
      }
      const headings = event.currentTarget.querySelectorAll("h1, h2, h3, h4, h5, h6");
      Array.from(headings)
        .find((heading) => slugify(heading.textContent ?? "") === slugify(part))
        ?.scrollIntoView();
      return;
    }
    if (!onWikiNavigate) return;
    const to = wikiLinkClickTarget(event);
    if (to === null) return;
    event.preventDefault();
    onWikiNavigate(to);
  }

  if (kind === "markdown" && markdownHtml) {
    return (
      <div
        className="page-body artifact-document"
        onClick={follow}
        // Safe: renderMarkdown runs it through DOMPurify.
        dangerouslySetInnerHTML={markdownHtml}
      />
    );
  }
  if (kind === "slides") {
    return (
      <SlidesPreview
        source={source}
        space={space}
        fullWindow={fullWindow}
        onWikiNavigate={onWikiNavigate}
      />
    );
  }
  if (kind === "sheet") {
    return <SheetPreview source={source} />;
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
        keepsData={keepsData}
        dataEnabled={dataEnabled}
        storageBridge={storageBridge}
        showResetKey={showResetKey}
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
