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

// --- wiki links ------------------------------------------------------------
// The forms are the ones the server's parser accepts: `reference_targets` in
// src/reef/indexfields.py and `parse_target` in src/reef/links.py.

/** The wiki links in rendered HTML, as the attributes and text a reader gets. */
function wikiLinks(html: string) {
  const holder = document.createElement("div");
  holder.innerHTML = html;
  return Array.from(holder.querySelectorAll("a.wikilink")).map((anchor) => ({
    href: anchor.getAttribute("href"),
    text: anchor.textContent,
    space: anchor.querySelector(".wikilink-space")?.textContent ?? null,
  }));
}

test("a wiki link to an engram in the same space becomes a link to it", () => {
  const html = renderMarkdown("See [[finances.md]] first.", "personal");
  expect(html).toBe(
    '<p>See <a href="/app/s/personal/engram/finances.md" class="wikilink" ' +
      'title="personal:finances.md">finances</a> first.</p>\n',
  );
});

test("a wiki link to another space goes there and shows the space quietly", () => {
  const html = renderMarkdown("[[family:plan.md]]", "personal");
  expect(wikiLinks(html)).toEqual([
    { href: "/app/s/family/engram/plan.md", text: "family plan", space: "family" },
  ]);
});

test("naming the engram's own space is the same as leaving it out", () => {
  expect(wikiLinks(renderMarkdown("[[personal:plan.md]]", "personal"))).toEqual([
    { href: "/app/s/personal/engram/plan.md", text: "plan", space: null },
  ]);
});

test("a label after a pipe is what the link shows", () => {
  const html = renderMarkdown("[[household:roof.md|the roof]] [[garden.md|]]", "personal");
  expect(wikiLinks(html)).toEqual([
    { href: "/app/s/household/engram/roof.md", text: "household the roof", space: "household" },
    // An empty label falls back to the engram's name.
    { href: "/app/s/personal/engram/garden.md", text: "garden", space: null },
  ]);
});

test("a heading after the path becomes the fragment the reading view jumps to", () => {
  const html = renderMarkdown("[[boiler.md#Yearly service]] [[ boiler.md#x ]]", "personal");
  expect(wikiLinks(html)).toEqual([
    {
      href: "/app/s/personal/engram/boiler.md#yearly-service",
      text: "boiler › Yearly service",
      space: null,
    },
    { href: "/app/s/personal/engram/boiler.md#x", text: "boiler › x", space: null },
  ]);
});

test("a path with folders links to the full path and shows only the name", () => {
  const html = renderMarkdown("[[projects/reef/plan.md]]", "personal");
  expect(wikiLinks(html)).toEqual([
    { href: "/app/s/personal/engram/projects/reef/plan.md", text: "plan", space: null },
  ]);
  expect(html).toContain('title="personal:projects/reef/plan.md"');
});

test("Dutch characters and spaces in a path are percent-encoded per segment", () => {
  const html = renderMarkdown("[[één map/Mijn financiën.md]] [[a:b?c.md#d.md]]", "personal");
  expect(wikiLinks(html)).toEqual([
    {
      href: "/app/s/personal/engram/%C3%A9%C3%A9n%20map/Mijn%20financi%C3%ABn.md",
      text: "Mijn financiën",
      space: null,
    },
    // "?" cannot start a query and ":" cannot start a scheme.
    { href: "/app/s/a/engram/b%3Fc.md#d-md", text: "a b?c › d.md", space: "a" },
  ]);
});

test("wiki-link syntax inside code stays as written", () => {
  const body = [
    "Inline `[[a.md]]` and ``[[b.md|x]]``.",
    "",
    "```",
    "[[c.md]]",
    "```",
    "",
    "~~~md",
    "[[d.md]]",
    "~~~",
    "",
    "    [[e.md]]",
  ].join("\n");
  const html = renderMarkdown(body, "personal");
  expect(wikiLinks(html)).toEqual([]);
  for (const written of ["[[a.md]]", "[[b.md|x]]", "[[c.md]]", "[[d.md]]", "[[e.md]]"]) {
    expect(html).toContain(written);
  }
  expect(renderMarkdownBlocks(body, "personal").map((block) => block.html).join("")).toBe(
    html,
  );
});

test("brackets that are not a wiki link stay as written", () => {
  for (const written of [
    "[[]]",
    "[[ ]]",
    "[[|label]]",
    "[[#heading]]",
    "[[:note.md]]",
    "[[space:]]",
    // No ".md" on the unclosed ones: linkify reads a bare "note.md" as a
    // web address (.md is a country domain), which is not what is tested.
    "[[note",
    "[[note]",
    "[[a[b]]]",
    "[[TODO]]",
    "[[family:plan]]",
    "[[boiler#Yearly service]]",
    "[[notes.txt]]",
  ]) {
    const html = renderMarkdown(`x ${written} y`, "personal");
    expect(wikiLinks(html)).toEqual([]);
    expect(html).toContain(written);
  }
  // A wiki link never runs over a line break.
  expect(wikiLinks(renderMarkdown("[[note\n.md]]", "personal"))).toEqual([]);
});

test("a target that could leave the engram address is not a link", () => {
  for (const written of [
    "[[../secret.md]]",
    "[[a/../../secret.md]]",
    "[[./a.md]]",
    "[[/etc/passwd]]",
    "[[a//b.md]]",
    "[[a/]]",
    "[[..:a.md]]",
    "[[a/b:c.md]]",
    "[[space:../a.md]]",
    // The router decodes the address before the view asks the API for it,
    // so an encoded dot segment is as dangerous as a plain one.
    "[[%2e%2e/%2E%2E/api/me]]",
    "[[.%2e/a.md]]",
    "[[%2e%2e:a.md]]",
  ]) {
    const html = renderMarkdown(`x ${written} y`, "personal");
    expect(wikiLinks(html)).toEqual([]);
    expect(html).toContain(written);
  }
  // The browser reads a backslash as "/" in a path. (Markdown itself drops
  // the backslash before a dot, so this one is checked without `toContain`.)
  expect(wikiLinks(renderMarkdown("[[a\\..\\..\\b.md]]", "personal"))).toEqual([]);
  expect(wikiLinks(renderMarkdown("[[a\\\\b:c.md]]", "personal"))).toEqual([]);
});

test("a target shaped like another scheme or host stays inside the app", () => {
  const html = renderMarkdown(
    "[[javascript:alert(1).md]] [[data:text/html,x.md]] [[https://evil.example/a.md]] [[//evil.example/a.md]]",
    "personal",
  );
  // "scheme:" is read as a space alias, so the address still starts at /s/.
  expect(wikiLinks(html)).toEqual([
    {
      href: "/app/s/javascript/engram/alert(1).md",
      text: "javascript alert(1)",
      space: "javascript",
    },
    { href: "/app/s/data/engram/text/html%2Cx.md", text: "data html,x", space: "data" },
  ]);
  // The two with "//" have an empty segment: not wiki links. What linkify
  // makes of the bare URL inside is an ordinary web link, as it always was.
  const holder = document.createElement("div");
  holder.innerHTML = html;
  for (const anchor of holder.querySelectorAll("a")) {
    const href = anchor.getAttribute("href")!;
    expect(href.startsWith("/app/s/") !== anchor.classList.contains("wikilink")).toBe(false);
  }
});

test("a wiki link cannot carry markup into the page", () => {
  const html = renderMarkdown('[[a.md|<img src=x onerror=alert(1)>]] [[a".md|"x]]', "personal");
  expect(html).not.toContain("<img");
  const holder = document.createElement("div");
  holder.innerHTML = html;
  expect(holder.querySelectorAll("a.wikilink").length).toBe(2);
  expect(holder.querySelectorAll("a.wikilink *").length).toBe(0);
  for (const anchor of holder.querySelectorAll("a")) {
    expect(anchor.getAttributeNames().sort()).toEqual(["class", "href", "title"]);
  }
});

test("a wiki link inside a markdown link's text does not nest anchors", () => {
  const html = renderMarkdown("[see [[a.md]] here](https://example.com)", "personal");
  const holder = document.createElement("div");
  holder.innerHTML = html;
  expect(holder.querySelectorAll("a a").length).toBe(0);
  expect(wikiLinks(html)).toEqual([
    { href: "/app/s/personal/engram/a.md", text: "a", space: null },
  ]);
});

test("wiki links render in headings and content of the split body too", () => {
  const blocks = renderMarkdownBlocks(
    "# About [[family:plan.md]]\n\nSee [[boiler.md#service|the boiler]].",
    "personal",
  );
  expect(blocks).toEqual([
    {
      kind: "heading",
      level: 1,
      // The plain text feeds the table of contents and the fold button.
      text: "About family plan",
      html:
        'About <a href="/app/s/family/engram/plan.md" class="wikilink" title="family:plan.md">' +
        '<span class="wikilink-space">family</span> plan</a>',
    },
    {
      kind: "content",
      html:
        '<p>See <a href="/app/s/personal/engram/boiler.md#service" class="wikilink" ' +
        'title="personal:boiler.md#service">the boiler</a>.</p>\n',
    },
  ]);
});

test("a checklist has boxes that show what is done", () => {
  const html = renderMarkdown("- [x] Pack *tent*\n- [ ] Book\n- [link](https://a.example)\n\n[ ] no list", "trip");
  const holder = document.createElement("div");
  holder.innerHTML = html;
  const boxes = [...holder.querySelectorAll("input")];
  expect(boxes.map((box) => [box.checked, box.disabled, box.getAttribute("aria-label")])).toEqual([
    [true, true, "Done"],
    [false, true, "To do"],
  ]);
  expect(holder.querySelector("li")!.textContent).toBe("Pack tent");
  expect(holder.querySelectorAll("li.task-item").length).toBe(2);
  expect(holder.querySelector("p:last-child")!.textContent).toBe("[ ] no list");
});
