/**
 * Shared artifact metadata and SVG data-URL helper reused by the signed-in app
 * and the public share page (`frontend/share/`).
 */

import type { FrameArtifactKind } from "./components/ArtifactFrame";

/** What a person calls each kind. */
const KINDS: Record<string, string> = {
  html: "Web page",
  react: "Interactive",
  svg: "Image",
  mermaid: "Diagram",
  markdown: "Document",
  slides: "Slides",
  sheet: "Sheet",
};

export function kindName(kind: string): string {
  return KINDS[kind] ?? kind;
}

export const INLINE_PREVIEWED = ["svg", "markdown", "slides", "sheet"];
export const FRAME_PREVIEWED: readonly FrameArtifactKind[] = ["html", "mermaid", "react"];

export const UNSHOWN_PLURALS: Record<string, string> = {
  html: "web pages",
  mermaid: "diagrams",
  react: "interactive pages",
};

export function isFrameKind(kind: string): kind is FrameArtifactKind {
  return (FRAME_PREVIEWED as readonly string[]).includes(kind);
}

/** Fixed abuse-report reasons accepted by the server; no free text. */
export type ReportReason = "deception" | "harmful" | "private" | "other";

export const REPORT_REASONS: ReadonlyArray<{ value: ReportReason; label: string }> = [
  { value: "deception", label: "Deception or impersonation" },
  { value: "harmful", label: "Harmful or dangerous content" },
  { value: "private", label: "Private information" },
  { value: "other", label: "Something else" },
];

/** Where the root element starts, past an XML declaration, comments and doctype. */
const SVG_ROOT = /^((?:\s|<\?[^]*?\?>|<!--[^]*?-->|<![^-][^>]*>)*<svg)(?=[\s/>])/;

/**
 * An SVG as an image address. Standing alone it must name its namespace, which
 * assistants leave out because a web page does not need it.
 */
export function svgImage(source: string): string {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(namedSvg(source))}`;
}

/** The same SVG with its namespace, which a file or image of its own needs. */
export function namedSvg(source: string): string {
  const root = new DOMParser().parseFromString(source, "image/svg+xml").documentElement;
  return root.localName === "svg" && !root.namespaceURI
    ? source.replace(SVG_ROOT, '$1 xmlns="http://www.w3.org/2000/svg"')
    : source;
}
