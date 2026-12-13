/**
 * Tests the real, exported `renderMarkdown` end-to-end (markdown-it → the
 * traversal-safe image rewrite → DOMPurify), not a re-implementation of its
 * internals. `bunfig.toml`'s `[test] preload` installs jsdom's `window`
 * before this file (or `markdown.ts`, or `dompurify`) is ever imported —
 * see `src/testSetup.ts` for why that has to happen before, not inside, a
 * test file.
 */

import { expect, test } from "bun:test";

import { renderMarkdown, renderMarkdownBlocks } from "./markdown";

test("a markdown table is wrapped in its own keyboard-scrollable region", () => {
  const html = renderMarkdown(
    "| Name | Role |\n| --- | --- |\n| Ana | Gardener |",
    "reef",
  );

  expect(html).toContain(
    '<div class="markdown-table-scroll" tabindex="0"><table>',
  );
  expect(html).toContain("<thead>");
  expect(html).toContain("<tbody>");
  expect(html).toContain("</table></div>");
});

test("a plain relative image src is rewritten under the space's image endpoint", () => {
  const html = renderMarkdown("![roof](attachments/xyz-123)", "reef");
  expect(html).toContain('src="/api/images/reef/attachments/xyz-123"');
});

test("a relative image src with characters needing escaping is percent-encoded per segment", () => {
  // "#" is left untouched by markdown-it's own link-destination
  // normalization (verified directly), so this demonstrates *our* encoding
  // step specifically, not markdown-it's.
  const html = renderMarkdown("![report](attachments/report#draft.png)", "reef");
  expect(html).toContain('src="/api/images/reef/attachments/report%23draft.png"');
});

test("a single-.. traversal segment is neutralized, not resolved outside the space", () => {
  const html = renderMarkdown("![x](../secret)", "reef");
  expect(html).toContain('src="/api/images/reef/invalid"');
  expect(html).not.toContain("..");
});

test("a multi-segment .. traversal is neutralized the same way", () => {
  const html = renderMarkdown("![x](../../secret)", "reef");
  expect(html).toContain('src="/api/images/reef/invalid"');
  expect(html).not.toContain("..");
});

test("a leading absolute-path src (no scheme) is neutralized, not passed through raw", () => {
  // An empty leading segment from a bare "/etc/passwd"-style src is exactly
  // as dangerous as "../..": it also escapes the intended
  // "/api/images/<space>/" prefix once the browser resolves the URL.
  const html = renderMarkdown("![x](/etc/passwd)", "reef");
  expect(html).toContain('src="/api/images/reef/invalid"');
});

test("a raw backslash never survives into the final src", () => {
  // Browsers treat "\\" as a path separator for special schemes (http/https)
  // exactly like "/", so a literal backslash reaching the final src would
  // be exactly as dangerous as an un-encoded "/" — markdown-it's own link
  // destination handling already percent-encodes it before our rewrite
  // rule ever runs (verified directly); this locks in that the final
  // output never regresses that, regardless of which layer did the work.
  const html = renderMarkdown("![x](a\\\\b)", "reef");
  expect(html).not.toMatch(/src="[^"]*\\/);
});

test("an absolute https image src passes through untouched", () => {
  const html = renderMarkdown("![x](https://example.com/pic.png)", "reef");
  expect(html).toContain('src="https://example.com/pic.png"');
});

test("a markdown <script> body renders as inert text, not an executable element", () => {
  const html = renderMarkdown("<script>alert(1)</script>", "reef");
  expect(html).not.toContain("<script");
  expect(html).toContain("&lt;script&gt;");
});

test("a raw onerror-bearing <img> body renders as inert text too", () => {
  const html = renderMarkdown("<img src=x onerror=alert(2)>", "reef");
  // The whole tag is escaped to text, so "onerror=alert" still appears —
  // as inert characters, not a live attribute. What matters is that no
  // real <img ...> element (with or without onerror) is ever produced.
  expect(html).not.toContain("<img ");
  expect(html).toContain("&lt;img src=x onerror=alert(2)&gt;");
});

test("a body without headings is one content block, identical to the plain render", () => {
  const body = "first\n\n- a\n- b\n\n| x | y |\n|---|---|\n| 1 | 2 |\n";
  expect(renderMarkdownBlocks(body, "reef")).toEqual([
    { kind: "content", html: renderMarkdown(body, "reef") },
  ]);
});

test("an empty body has no blocks", () => {
  expect(renderMarkdownBlocks("", "reef")).toEqual([]);
});

test("the body splits at each top-level heading", () => {
  const blocks = renderMarkdownBlocks(
    "intro\n\n# One\n\nalpha\n\n## Two `code` *em*\n\n### Three\n\nbeta",
    "reef",
  );
  expect(blocks).toEqual([
    { kind: "content", html: "<p>intro</p>\n" },
    { kind: "heading", level: 1, text: "One", html: "One" },
    { kind: "content", html: "<p>alpha</p>\n" },
    {
      kind: "heading",
      level: 2,
      text: "Two code em",
      html: "Two <code>code</code> <em>em</em>",
    },
    { kind: "heading", level: 3, text: "Three", html: "Three" },
    { kind: "content", html: "<p>beta</p>\n" },
  ]);
});

test("a heading inside a quote stays in its content block", () => {
  const blocks = renderMarkdownBlocks("> ## Quoted\n> text", "reef");
  expect(blocks.map((block) => block.kind)).toEqual(["content"]);
  expect(blocks[0]?.html).toContain("<h2>Quoted</h2>");
});

test("the blocks joined are the plain render, apart from the heading tags", () => {
  const body = "# A\n\none ![x](attachments/k)\n\n## B\n\n```\ncode\n```\n";
  const joined = renderMarkdownBlocks(body, "reef")
    .map((block) =>
      block.kind === "heading"
        ? `<h${block.level}>${block.html}</h${block.level}>\n`
        : block.html,
    )
    .join("");
  expect(joined).toBe(renderMarkdown(body, "reef"));
});

test("heading HTML is sanitized like the rest", () => {
  const [heading] = renderMarkdownBlocks("# [x](javascript:alert(1)) <b>raw</b>", "reef");
  expect(heading?.html).not.toContain("href");
  expect(heading?.html).not.toContain("<b>");
});
