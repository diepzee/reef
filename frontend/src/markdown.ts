/**
 * Render an engram body's markdown to sanitized HTML.
 *
 * Engram bodies are untrusted author input (any space member can write one),
 * so the pipeline is fixed: markdown-it with raw HTML disabled, a rule
 * override that rewrites relative image sources to the ACL-checked image
 * endpoint, then DOMPurify over the result. Every caller renders the
 * output via `dangerouslySetInnerHTML` on the strength of that sanitize
 * step — it is not optional.
 */

import DOMPurify from "dompurify";
import MarkdownIt from "markdown-it";

/** Render-time context threaded through markdown-it's renderer rules. */
interface RenderEnv {
  space: string;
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
    : segments.map(encodeURIComponent).join("/");
  return `/api/images/${encodeURIComponent(space)}/${key}`;
}

const md: MarkdownIt = new MarkdownIt({ html: false, linkify: true });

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
    if (attr) {
      attr[1] = resolveImageSrc(attr[1], (env as RenderEnv).space);
    }
  }
  return defaultImageRule(tokens, idx, options, env, self);
};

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
 *     relative image sources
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
 *     relative image sources
 * :returns: sanitized HTML safe to pass to `dangerouslySetInnerHTML`
 */
export function renderMarkdown(body: string, space: string): string {
  const html = md.render(body, { space } satisfies RenderEnv);
  return DOMPurify.sanitize(html);
}
