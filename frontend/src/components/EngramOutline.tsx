/**
 * Reading aids for a long engram: sections that fold at their heading, and
 * a table of contents beside the text.
 *
 * `useEngramReading` owns the state and `EngramBody`, `EngramOutline` and
 * `FoldAllButton` render from it, so `EngramView` can place the three where
 * its layout wants them. The logic itself (what a fold hides, what a jump
 * unfolds, which heading is current) lives in `engramOutline.ts` as pure
 * functions.
 *
 * A folded section is not rendered at all rather than hidden with CSS, so a
 * jump has to unfold its target before it can scroll there. Every jump is a
 * URL fragment: the table of contents is made of links to `#<heading id>`,
 * and the hook acts on the fragment whenever the location changes.
 *
 * An engram without headings renders the same single `div` it always did.
 */

import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type MouseEvent,
  type RefObject,
} from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import {
  activeHeading,
  buildOutline,
  loadFolds,
  OUTLINE_MIN_HEADINGS,
  revealHeading,
  saveFolds,
  toggleFold,
  visibleBlocks,
  type OutlineEntry,
} from "../engramOutline";
import type { ReadingPlace } from "../liveEditor";
import { renderMarkdownBlocks, wikiLinkClickTarget } from "../markdown";

/**
 * How far down the viewport a heading counts as reached: the headings' 110px
 * scroll margin, which clears both bars (see `.fold-heading` in app.css), and
 * some slack so a heading that was just jumped to is the current one.
 */
const READING_LINE = 128;

/** A block of the body, ready to render. */
type ReadingBlock =
  | { kind: "heading"; key: string; id: string; level: number; text: string; html: string }
  | { kind: "content"; key: string; html: string };

/** Everything the reading view needs to render a body with folds and an outline. */
export interface EngramReading {
  blocks: ReadingBlock[];
  outline: OutlineEntry[];
  folded: ReadonlySet<string>;
  /** Id of the heading the reader is in, or `null` above the first one. */
  activeId: string | null;
  /** Attach to the body's element; headings are looked up inside it. */
  bodyRef: RefObject<HTMLDivElement | null>;
  /** Where the reader is now, for the editor. */
  place: () => ReadingPlace | undefined;
  toggle: (id: string) => void;
  /** Unfold everything if anything is folded, otherwise fold everything. */
  toggleAll: () => void;
}

/**
 * Split an engram's body into foldable sections and track their state.
 *
 * :param space: the engram's space alias
 * :param path: the engram's path; with `space` it keys the remembered folds
 * :param body: the engram's markdown body, or `null` while it is loading
 */
export function useEngramReading(
  space: string,
  path: string,
  body: string | null,
): EngramReading {
  const location = useLocation();
  const bodyRef = useRef<HTMLDivElement | null>(null);

  const { blocks, outline } = useMemo(() => {
    const rendered = body === null ? [] : renderMarkdownBlocks(body, space);
    const entries = buildOutline(rendered.filter((block) => block.kind === "heading"));
    let heading = 0;
    const withIds = rendered.map((block, index): ReadingBlock => {
      if (block.kind === "content") return { ...block, key: `content-${index}` };
      const { id } = entries[heading++]!;
      return { ...block, key: id, id };
    });
    return { blocks: withIds, outline: entries };
  }, [body, space]);

  // The folds are what storage remembers until the reader changes one. Tying
  // the change to the `remembered` it replaced means a newly loaded engram
  // starts from its own memory with no effect, and so no flash of the
  // previous engram's folds.
  const remembered = useMemo(() => loadFolds(space, path, outline), [space, path, outline]);
  const [changed, setChanged] = useState<{
    from: ReadonlySet<string>;
    to: ReadonlySet<string>;
  } | null>(null);
  const folded = changed?.from === remembered ? changed.to : remembered;

  function setFolded(next: ReadonlySet<string>) {
    setChanged({ from: remembered, to: next });
    saveFolds(space, path, next);
  }

  // A fresh object per jump, so jumping to the same heading twice scrolls twice.
  const [jump, setJump] = useState<{ id: string } | null>(null);
  // After a jump the target is current until the reader scrolls away. Without
  // this, a short section near the end never reaches the reading line and
  // the table of contents would mark the section above the one clicked.
  const held = useRef<{ id: string; scrollY: number } | null>(null);
  const [activeId, setActiveId] = useState<string | null>(null);

  function headingElements(): HTMLElement[] {
    return Array.from(
      bodyRef.current?.querySelectorAll<HTMLElement>(".fold-heading") ?? [],
    );
  }

  // A URL fragment naming a heading is a jump: on arrival, and on every
  // click in the table of contents. `location.key` rather than the hash,
  // because clicking the entry you are already on is a new navigation to the
  // same hash and should still scroll back to it.
  useEffect(() => {
    let id: string;
    try {
      id = decodeURIComponent(location.hash.slice(1));
    } catch {
      return;
    }
    if (!outline.some((entry) => entry.id === id)) return;
    const next = revealHeading(outline, folded, id);
    if (next !== folded) setFolded(next);
    setJump({ id });
  }, [location.key, outline]);

  // Runs after the render that unfolded the target, so the heading exists.
  useEffect(() => {
    if (!jump) return;
    const target = headingElements().find((element) => element.id === jump.id);
    if (!target) return;
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: "start" });
    held.current = { id: jump.id, scrollY: window.scrollY };
    setActiveId(jump.id);
  }, [jump]);

  const hasOutline = outline.length >= OUTLINE_MIN_HEADINGS;
  useEffect(() => {
    if (!hasOutline) return;
    let frame = 0;
    const measure = () => {
      frame = 0;
      if (held.current && Math.abs(window.scrollY - held.current.scrollY) < 2) {
        setActiveId(held.current.id);
        return;
      }
      held.current = null;
      const tops = headingElements().map((element) => ({
        id: element.id,
        top: element.getBoundingClientRect().top,
      }));
      setActiveId(activeHeading(tops, READING_LINE));
    };
    const onScroll = () => {
      if (!frame) frame = window.requestAnimationFrame(measure);
    };
    measure();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, [hasOutline, blocks, folded]);

  return {
    blocks,
    outline,
    folded,
    activeId,
    bodyRef,
    place() {
      // At the top there is nothing to go back to.
      if (window.scrollY === 0) return undefined;
      const near = headingElements()
        .map((element) => ({
          heading: outline.findIndex((entry) => entry.id === element.id),
          top: element.getBoundingClientRect().top,
        }))
        .sort((one, other) => Math.abs(one.top - READING_LINE) - Math.abs(other.top - READING_LINE))[0];
      const start = document.querySelector(".reading-body")?.getBoundingClientRect().top ?? 0;
      return near ?? { heading: -1, top: start };
    },
    toggle: (id) => setFolded(toggleFold(folded, id)),
    toggleAll: () =>
      setFolded(folded.size > 0 ? new Set() : new Set(outline.map((entry) => entry.id))),
  };
}

/** The engram's body, with a fold control on every heading. */
export function EngramBody({ reading }: { reading: EngramReading }) {
  const { blocks, outline, folded, bodyRef, toggle } = reading;
  const navigate = useNavigate();

  // The body is injected HTML, so its wiki links are plain anchors. One
  // handler on the body turns a click on any of them into a navigation
  // inside the app instead of a reload of the whole app.
  function followWikiLink(event: MouseEvent<HTMLElement>) {
    const to = wikiLinkClickTarget(event);
    if (to === null) return;
    event.preventDefault();
    navigate(to);
  }

  if (outline.length === 0) {
    return (
      <div
        className="page-body reading-body"
        onClick={followWikiLink}
        // Safe: renderMarkdownBlocks runs every block through DOMPurify.
        dangerouslySetInnerHTML={{ __html: blocks[0]?.html ?? "" }}
      />
    );
  }

  return (
    <div className="page-body reading-body" ref={bodyRef} onClick={followWikiLink}>
      {visibleBlocks(blocks, folded).map((block) => {
        if (block.kind === "content") {
          return (
            <div
              key={block.key}
              // Safe: renderMarkdownBlocks runs every block through DOMPurify.
              dangerouslySetInnerHTML={{ __html: block.html }}
            />
          );
        }
        const Heading = `h${block.level}` as "h1" | "h2" | "h3" | "h4" | "h5" | "h6";
        const isFolded = folded.has(block.id);
        return (
          // tabIndex -1: a jump moves focus here, so the next Tab continues
          // from the section rather than from the table of contents.
          <Heading
            key={block.key}
            id={block.id}
            className={`fold-heading ${isFolded ? "fold-heading-folded" : ""}`}
            tabIndex={-1}
          >
            <button
              type="button"
              className="fold-toggle"
              aria-expanded={!isFolded}
              aria-label={`${isFolded ? "Expand" : "Collapse"} ${block.text}`}
              onClick={() => toggle(block.id)}
            >
              <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
                <path d="M4.5 2.5 8 6l-3.5 3.5" />
              </svg>
            </button>
            <span
              // Safe: renderMarkdownBlocks runs every block through DOMPurify.
              dangerouslySetInnerHTML={{ __html: block.html }}
            />
          </Heading>
        );
      })}
    </div>
  );
}

/** One button that folds every section, or unfolds them all again. */
export function FoldAllButton({ reading }: { reading: EngramReading }) {
  if (reading.outline.length === 0) return null;
  return (
    <button type="button" className="page-bar-fold" onClick={reading.toggleAll}>
      {reading.folded.size > 0 ? "Expand all" : "Collapse all"}
    </button>
  );
}

/**
 * The table of contents. Beside the text where there is room; otherwise a
 * menu above it, which app.css switches on the reading layout's width.
 */
export function EngramOutline({ reading }: { reading: EngramReading }) {
  const { outline, activeId } = reading;
  const [menuOpen, setMenuOpen] = useState(false);

  const topLevel = Math.min(...outline.map((entry) => entry.level));

  return (
    <nav className="outline" aria-label="Contents">
      <button
        type="button"
        className="outline-menu"
        aria-expanded={menuOpen}
        aria-controls="engram-outline-list"
        onClick={() => setMenuOpen(!menuOpen)}
      >
        Contents
        <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
          <path d="M4.5 2.5 8 6l-3.5 3.5" />
        </svg>
      </button>
      <p className="outline-label" aria-hidden="true">
        Contents
      </p>
      <ol
        id="engram-outline-list"
        className={`outline-list ${menuOpen ? "outline-list-open" : ""}`}
      >
        {outline.map((entry) => (
          <li key={entry.id}>
            <Link
              to={`#${entry.id}`}
              className={`outline-link outline-depth-${Math.min(entry.level - topLevel, 3)}`}
              aria-current={entry.id === activeId ? "location" : undefined}
              onClick={() => setMenuOpen(false)}
            >
              {entry.text}
            </Link>
          </li>
        ))}
      </ol>
    </nav>
  );
}
