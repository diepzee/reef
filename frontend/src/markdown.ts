/**
 * Render an engram body's markdown to sanitized HTML.
 *
 * Engram bodies are untrusted author input (any space member can write one),
 * so the pipeline is fixed: markdown-it with raw HTML disabled, a rule
 * override that rewrites stored images and file links to ACL-checked
 * endpoints and artifact links to the artifact's page, a rule that turns
 * `[[wiki links]]` into links to other engrams, then DOMPurify over the
 * result. Every caller renders the
 * output via `dangerouslySetInnerHTML` on the strength of that sanitize
 * step — it is not optional.
 */

import { engramUrl, encodePath } from "./resourceUrls";
import DOMPurify from "dompurify";
import MarkdownIt from "markdown-it";
import type { MouseEvent } from "react";

import { slugify } from "./engramOutline";

/** Render-time context threaded through markdown-it's renderer rules. */
interface RenderEnv {
  space: string;
  /** Show an image from another site as a link, so nothing is fetched. */
  linkRemoteImages?: boolean;
}

/** Matches an absolute URL (has a scheme, e.g. `https://`) or a protocol-relative one. */
const ABSOLUTE_URL = /^([a-z][a-z0-9+.-]*:|\/\/)/i;

/**
 * A relative src that resolves outside the space's image root gets pointed
 * here instead — a key no attachment can ever have, so it 404s rather than
 * ever reaching a page the browser would resolve the traversal against.
 */
const INVALID_IMAGE_SRC = "invalid";

/**
 * Rewrite a markdown image src to the space-scoped image endpoint.
 *
 * Engram bodies reference attachments by their storage key, e.g.
 * `![roof](attachments/xyz)`, and those relative sources need to resolve
 * against the ACL-checked `/api/images/<space>/<key>` route rather than as
 * a bare (and unauthenticated) relative URL. The rewrite has to defend
 * against path traversal, though: naively concatenating an untrusted
 * relative src (`../../secret`) would let an engram author smuggle a
 * cookie-authenticated request to an arbitrary same-origin path past the
 * intended `/api/images/<space>/` prefix, once every viewer's browser
 * resolves the `..` segments. Every path segment is therefore validated
 * (no empty/`.`/`..` segment survives) and percent-encoded before being
 * rejoined, so no character in a key — including a literal `/` or `\` —
 * can be reinterpreted as a path separator by the browser's own URL
 * resolution.
 *
 * :param src: the image src exactly as written in the markdown body
 * :param space: the space alias the engram belongs to
 * :returns: `src` untouched if absolute; otherwise the rewritten,
 *     traversal-safe `/api/images/<space>/<key>` URL
 */
function resolveImageSrc(src: string, space: string): string {
  if (ABSOLUTE_URL.test(src)) {
    return src;
  }
  const segments = src.split("/");
  const hasTraversal = segments.some(
    (segment) => segment === "" || segment === "." || segment === "..",
  );
  const key = hasTraversal
    ? INVALID_IMAGE_SRC
    : encodePath(src);
  return `/api/images/${encodeURIComponent(space)}/${key}`;
}

/** `artifact/<id>`: how an engram links to an artifact in its own space. */
const ARTIFACT_LINK = /^artifact\/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})$/i;

/**
 * Class on every rendered link to an engram or an artifact; app.css styles it
 * and clicks look for it.
 */
const WIKI_LINK_CLASS = "wikilink";

/**
 * Where the app lives on the site; the router's basename in App.tsx. A plain
 * anchor needs it, or opening it in a new tab leaves the app.
 */
export const APP_BASE = "/app";

/**
 * `[[target]]` at the current position. The same shape as the server's
 * `_WIKI_LINK_RE` in `src/reef/indexfields.py`: no bracket and no line
 * break inside.
 */
const WIKI_LINK = /\[\[([^[\]\n]+)\]\]/y;

/** A `.` or `..` path segment, also when written percent-encoded. */
const DOT_SEGMENT = /^(\.|%2e){1,2}$/i;

/** A wiki link, parsed and safe to render. */
export interface WikiLink {
  /** In-app address of the target engram. */
  href: string;
  /** The space alias, only when the link leaves the engram's own space. */
  otherSpace: string | null;
  /** The text to show. */
  label: string;
  /** The target in full, as `space:path`, for the tooltip. */
  title: string;
}

/**
 * Whether one piece of a wiki-link target can become a URL path segment.
 *
 * Keep the wiki-link grammar unchanged: backslashes and encoded dot segments
 * remain plain text here. Ordinary links and index entries can address literal
 * backslashes and percent signs through the resource URL helpers.
 *
 * :param segment: a space alias, or one `/`-separated part of an engram path
 * :returns: false when the segment must not be linked
 */
function isSafeSegment(segment: string): boolean {
  return segment !== "" && !segment.includes("\\") && !DOT_SEGMENT.test(segment);
}

/**
 * Parse the inside of a `[[wiki link]]` the way the server does.
 *
 * The server's parser is the definition (`reference_targets` in
 * `src/reef/indexfields.py` and `parse_target` in `src/reef/links.py`):
 * `path`, `space:path`, an optional `#heading` after the path and an
 * optional `|label` at the end. Paths may have folders.
 *
 * The address is built only from validated, percent-encoded parts behind a
 * fixed `/s/` prefix, so no target can become another scheme, host or path.
 * A target that fails validation is not a link: the caller leaves the text
 * as written.
 *
 * Without a label the link shows the engram's file name: no folders and no
 * `.md`. The full target stays available as the tooltip.
 *
 * :param inner: the text between `[[` and `]]`
 * :param space: the space alias of the engram being rendered
 * :returns: the link, or `null` when the text is not a valid wiki link
 */
export function parseWikiLink(inner: string, space: string): WikiLink | null {
  const pipe = inner.indexOf("|");
  const target = (pipe < 0 ? inner : inner.slice(0, pipe)).trim();
  const written = pipe < 0 ? "" : inner.slice(pipe + 1).trim();

  const colon = target.indexOf(":");
  const alias = colon < 0 ? space : target.slice(0, colon).trim();
  const rest = colon < 0 ? target : target.slice(colon + 1);
  const hash = rest.indexOf("#");
  const path = (hash < 0 ? rest : rest.slice(0, hash)).trim();
  const heading = hash < 0 ? "" : rest.slice(hash + 1).trim();

  const segments = path.split("/");
  if (!isSafeSegment(alias) || alias.includes("/") || !segments.every(isSafeSegment)) {
    return null;
  }
  // Every engram's path ends in `.md`. Without it the target can never be
  // an engram, and prose such as `[[TODO]]` should stay prose.
  if (!/\.md$/i.test(path)) return null;

  // Headings in the reading view get their id from `slugify`, so the same
  // function turns the written heading into the fragment that jumps there.
  const fragment = heading ? `#${encodeURIComponent(slugify(heading))}` : "";
  const name = segments[segments.length - 1]!.replace(/\.md$/i, "");
  return {
    href: `${engramUrl(alias, path)}${fragment}`,
    otherSpace: alias === space ? null : alias,
    label: written || (heading ? `${name} › ${heading}` : name),
    title: `${alias}:${path}${heading ? `#${heading}` : ""}`,
  };
}

/**
 * The in-app address to go to for a click inside rendered markdown.
 *
 * Rendered markdown is injected as HTML, so its wiki links are plain
 * anchors and a click on one would reload the whole app. The element that
 * mounts the HTML handles clicks itself and navigates in the app. A click
 * with a modifier key or another mouse button is left to the browser, so
 * opening in a new tab keeps working.
 *
 * :param event: a click on, or inside, the element that mounts the HTML
 * :returns: the address of the wiki link that was clicked, or `null` when
 *     the browser should handle the click
 */
export function wikiLinkClickTarget(event: MouseEvent<HTMLElement>): string | null {
  if (
    event.defaultPrevented ||
    event.button !== 0 ||
    event.metaKey ||
    event.ctrlKey ||
    event.shiftKey ||
    event.altKey
  ) {
    return null;
  }
  const anchor = (event.target as Element).closest(`a.${WIKI_LINK_CLASS}`);
  const href = anchor?.getAttribute("href");
  return href?.startsWith(`${APP_BASE}/s/`) ? href.slice(APP_BASE.length) : null;
}

const md: MarkdownIt = new MarkdownIt({ html: false, linkify: true });

/*
 * Wiki links. An inline rule, so markdown-it's own parsing decides what is
 * prose: text in a code span or a code block never reaches it. It runs
 * before the standard link rule, which would otherwise claim the opening
 * bracket. Anchors cannot nest: markdown-it gives up on a markdown link
 * whose text holds another link, so there the wiki link wins.
 */
md.inline.ruler.before("link", "wikilink", (state, silent) => {
  if (!(state.env as RenderEnv).space) return false;
  if (!state.src.startsWith("[[", state.pos)) return false;
  WIKI_LINK.lastIndex = state.pos;
  const match = WIKI_LINK.exec(state.src);
  if (!match) return false;
  const link = parseWikiLink(match[1]!, (state.env as RenderEnv).space);
  if (!link) return false;

  if (!silent) {
    const open = state.push("link_open", "a", 1);
    open.attrs = [
      ["href", APP_BASE + link.href],
      ["class", WIKI_LINK_CLASS],
      ["title", link.title],
    ];
    if (link.otherSpace) {
      state.push("wikilink_space_open", "span", 1).attrs = [["class", "wikilink-space"]];
      state.push("text", "", 0).content = link.otherSpace;
      state.push("wikilink_space_close", "span", -1);
      // A real space, so copied text and a heading's plain text read well.
      state.push("text", "", 0).content = " ";
    }
    state.push("text", "", 0).content = link.label;
    state.push("link_close", "a", -1);
  }
  state.pos += match[0].length;
  return true;
});

/*
 * A table can be wider than the reading column, especially on a phone.
 * Keep that overflow local to the table instead of making the whole page
 * scroll sideways. The wrapper class is also shared by EngramView and the
 * editor preview, so both surfaces get exactly the same treatment.
 */
md.renderer.rules.table_open = () =>
  '<div class="markdown-table-scroll" tabindex="0"><table>\n';
md.renderer.rules.table_close = () => "</table></div>\n";

const defaultImageRule =
  md.renderer.rules.image ??
  ((tokens, idx, options, _env, self) => self.renderToken(tokens, idx, options));

md.renderer.rules.image = (tokens, idx, options, env, self) => {
  const token = tokens[idx];
  if (token) {
    const srcIndex = token.attrIndex("src");
    const attr = srcIndex >= 0 ? token.attrs?.[srcIndex] : undefined;
    if (attr && (env as RenderEnv).linkRemoteImages && ABSOLUTE_URL.test(attr[1])) {
      const { escapeHtml } = md.utils;
      return `<a href="${escapeHtml(attr[1])}">Image: ${escapeHtml(token.content || attr[1])}</a>`;
    }
    if (attr && !(env as RenderEnv).space && !ABSOLUTE_URL.test(attr[1])) {
      const { escapeHtml } = md.utils;
      return `<span>Image: ${escapeHtml(token.content || attr[1])}</span>`;
    }
    if (attr) {
      attr[1] = resolveImageSrc(attr[1], (env as RenderEnv).space);
    }
  }
  return defaultImageRule(tokens, idx, options, env, self);
};

const defaultLinkRule =
  md.renderer.rules.link_open ??
  ((tokens, idx, options, _env, self) => self.renderToken(tokens, idx, options));

md.renderer.rules.link_open = (tokens, idx, options, env, self) => {
  const token = tokens[idx];
  const href = token?.attrGet("href");
  const artifact = href && ARTIFACT_LINK.exec(href);
  // Only the stored-file and artifact forms belong to this rule. Ordinary URLs
  // and wiki links keep their destinations and browser navigation behavior.
  if (token && (artifact || href?.startsWith("attachments/"))) {
    const space = (env as RenderEnv).space;
    // The alias is one route parameter. Dot aliases normalize away even
    // when encoded; slashes cannot survive the server's route decoding.
    if (!space || space === "." || space === ".." || space.includes("/")) {
      token.attrs = token.attrs?.filter(([name]) => name !== "href") ?? null;
    } else if (artifact) {
      const id = artifact[1]!.toLowerCase();
      token.attrSet("href", `${APP_BASE}/s/${encodeURIComponent(space)}/artifact/${id}`);
      token.attrJoin("class", WIKI_LINK_CLASS);
    } else {
      // Share the image rule's path validation and encoding, then select the
      // download endpoint. The matched relative form always has this prefix.
      const url = resolveImageSrc(href!, space).replace(/^\/api\/images\//, "/api/files/");
      token.attrSet("href", url);
    }
  }
  return defaultLinkRule(tokens, idx, options, env, self);
};

/*
 * Checklists. `- [ ] text` is a list item with a box, which only shows whether
 * it is ticked: the editor is where it can be changed.
 */
md.core.ruler.after("inline", "checklist", (state) => {
  state.tokens.forEach((token, at) => {
    const first = token.children?.[0];
    if (token.type !== "inline" || first?.type !== "text") return;
    const item = state.tokens[at - 2];
    if (item?.type !== "list_item_open" || state.tokens[at - 1]?.type !== "paragraph_open") return;
    const box = /^\[([ xX])\](?:\s+|$)/.exec(first.content);
    if (!box) return;
    first.content = first.content.slice(box[0].length);
    item.attrJoin("class", "task-item");
    const drawn = new state.Token("task_box", "input", 0);
    drawn.attrs = [["type", "checkbox"], ["class", "task-box"], ["disabled", ""]];
    if (box[1] !== " ") drawn.attrs.push(["checked", ""]);
    drawn.attrs.push(["aria-label", box[1] === " " ? "To do" : "Done"]);
    token.children!.unshift(drawn);
  });
});

/** One top-level piece of a rendered engram body. */
export type MarkdownBlock =
  | {
      kind: "heading";
      /** 1 to 6, for `<h1>` to `<h6>`. */
      level: number;
      /** The heading's plain text, for a table of contents or a label. */
      text: string;
      /** Sanitized HTML of the heading's contents, without the `<hN>` tag. */
      html: string;
    }
  | {
      kind: "content";
      /** Sanitized HTML of everything up to the next top-level heading. */
      html: string;
    };

/**
 * Render an engram's markdown body to sanitized HTML, split at its headings.
 *
 * The reading view folds sections and lists headings, so it needs the body
 * in pieces. The split happens on markdown-it's tokens and every piece goes
 * through DOMPurify on its own: nothing here re-parses sanitized HTML, so the
 * safety argument is the same as for `renderMarkdown`. Only top-level
 * headings split the body. One inside a quote or a list item stays part of
 * the content block around it.
 *
 * :param body: the engram's markdown body
 * :param space: the space alias the engram belongs to, used to rewrite
 *     relative image sources and stored-file links
 * :returns: the body's blocks in order; their HTML joined is what
 *     `renderMarkdown` returns, minus the heading tags
 */
export function renderMarkdownBlocks(body: string, space: string): MarkdownBlock[] {
  const env = { space } satisfies RenderEnv;
  const tokens = md.parse(body, env);
  const blocks: MarkdownBlock[] = [];
  let run: typeof tokens = [];

  const flush = () => {
    if (run.length === 0) return;
    const html = md.renderer.render(run, md.options, env);
    blocks.push({ kind: "content", html: DOMPurify.sanitize(html) });
    run = [];
  };

  for (let i = 0; i < tokens.length; i += 1) {
    const token = tokens[i]!;
    if (token.type !== "heading_open" || token.level !== 0) {
      run.push(token);
      continue;
    }
    flush();
    // markdown-it always emits heading_open, inline, heading_close.
    const children = tokens[i + 1]?.children ?? [];
    blocks.push({
      kind: "heading",
      level: Number(token.tag.slice(1)),
      text: children
        .map((child) =>
          child.type === "softbreak" || child.type === "hardbreak" ? " " : child.content,
        )
        .join("")
        .trim(),
      html: DOMPurify.sanitize(md.renderer.renderInline(children, md.options, env)),
    });
    i += 2;
  }
  flush();
  return blocks;
}

/**
 * Render an engram's markdown body to sanitized HTML.
 *
 * :param body: the engram's markdown body
 * :param space: the space alias the engram belongs to, used to rewrite
 *     relative image sources and stored-file links
 * :param linkRemoteImages: show images from other sites as links, so that
 *     opening the text does not tell those sites who reads it
 * :returns: sanitized HTML safe to pass to `dangerouslySetInnerHTML`
 */
export function renderMarkdown(body: string, space: string, linkRemoteImages = false): string {
  const html = md.render(body, { space, linkRemoteImages } satisfies RenderEnv);
  return DOMPurify.sanitize(html);
}
