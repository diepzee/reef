/**
 * Interactive slide deck viewer for `slides` artifacts.
 *
 * Splits Markdown on `---` and renders one slide at a time through the same
 * DOMPurify Markdown route used for documents, with Previous/Next buttons,
 * keyboard arrows, and full-window support.
 */

import { useEffect, useMemo, useState, type MouseEvent } from "react";

import { splitSlides } from "../artifactSlides";
import { slugify } from "../engramOutline";
import { renderMarkdown, wikiLinkClickTarget } from "../markdown";

export interface SlidesPreviewProps {
  source: string;
  space?: string;
  fullWindow?: boolean;
  onWikiNavigate?: (to: string) => void;
}

export function SlidesPreview({
  source,
  space = "",
  fullWindow = false,
  onWikiNavigate,
}: SlidesPreviewProps) {
  const slides = useMemo(() => splitSlides(source), [source]);
  const [index, setIndex] = useState(0);

  const clamped = Math.min(index, slides.length - 1);
  useEffect(() => {
    if (index !== clamped) setIndex(clamped);
  }, [index, clamped]);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (event.key === "ArrowRight" || event.key === "PageDown") {
        setIndex((i) => Math.min(slides.length - 1, i + 1));
      } else if (event.key === "ArrowLeft" || event.key === "PageUp") {
        setIndex((i) => Math.max(0, i - 1));
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [slides.length]);

  function follow(event: MouseEvent<HTMLElement>) {
    // A link within the slide jumps by itself: the page's own `#` holds the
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

  const current = slides[clamped] ?? "";
  const slideHtml = useMemo(
    () => ({ __html: renderMarkdown(current, space, true) }),
    [current, space],
  );

  return (
    <div className={`artifact-slides ${fullWindow ? "artifact-slides-full" : ""}`}>
      <div
        className="page-body artifact-slide-card"
        onClick={follow}
        // Safe: renderMarkdown runs through DOMPurify with raw HTML disabled.
        dangerouslySetInnerHTML={slideHtml}
      />
      <div className="artifact-slides-nav" role="group" aria-label="Slide navigation">
        <button
          type="button"
          disabled={clamped === 0}
          onClick={() => setIndex((i) => Math.max(0, i - 1))}
        >
          Previous
        </button>
        <span className="artifact-slides-count">
          Slide {clamped + 1} of {slides.length}
        </span>
        <button
          type="button"
          disabled={clamped >= slides.length - 1}
          onClick={() => setIndex((i) => Math.min(slides.length - 1, i + 1))}
        >
          Next
        </button>
      </div>
    </div>
  );
}
