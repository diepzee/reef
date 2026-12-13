/**
 * Renders public/reef.svg to the raster icons the backend serves
 * (src/reef/web/static.py):
 *
 * - reef-icon.png: the bare mark on a transparent ground, for /favicon.ico.
 * - reef-touch-icon.png: the mark in its dark colours on an opaque near-black
 *   square, for /apple-touch-icon.png. One image has to serve both home-screen
 *   modes: iOS takes no dark variant from a website. It paints transparency
 *   black, and in dark mode it repaints a light ground dark while leaving the
 *   mark alone, either of which swallows a black half. A dark ground with the
 *   light and coral mark is left as it is in both modes.
 *
 * Run: bun run scripts/render-icons.ts
 */
import { Resvg } from "@resvg/resvg-js";

const svg = await Bun.file(new URL("../public/reef.svg", import.meta.url)).text();

const SIZE = 180;
/** The mark's share of the touch icon; the rest is room around it. */
const MARK = 0.62;
const GROUND = "#0a0a0a";
/** The mark's light-scheme colours, and what the touch icon draws instead. */
const DARK_MARK: Record<string, string> = { "#0a0a0a": "#ededed", "#c4452b": "#f27457" };

// The source carries both schemes behind a media query, which resvg does not
// evaluate; drop it and recolour the light scheme, so the result is explicit.
const darkMark = Object.entries(DARK_MARK).reduce(
  (mark, [from, to]) => mark.replaceAll(from, to),
  svg.replace(/@media \(prefers-color-scheme: dark\) \{[\s\S]*?\}\s*\}/, ""),
);

const inset = (SIZE * (1 - MARK)) / 2;
const span = SIZE * MARK;
const touch = `<svg xmlns="http://www.w3.org/2000/svg" width="${SIZE}" height="${SIZE}" viewBox="0 0 ${SIZE} ${SIZE}">
  <rect width="${SIZE}" height="${SIZE}" fill="${GROUND}"/>
  ${darkMark.replace("<svg ", `<svg x="${inset}" y="${inset}" width="${span}" height="${span}" `)}
</svg>`;

for (const { out, source } of [
  { out: "../public/reef-icon.png", source: svg },
  { out: "../public/reef-touch-icon.png", source: touch },
]) {
  const png = new Resvg(source, { fitTo: { mode: "width", value: SIZE } }).render().asPng();
  await Bun.write(new URL(out, import.meta.url), png);
  console.log(`${out}: ${png.length} bytes at ${SIZE}px`);
}
