/**
 * Renders public/reef.svg to the raster icons the backend serves
 * (src/reef/web/static.py):
 *
 * - reef-icon.png: the bare mark on a transparent ground, for /favicon.ico.
 * - reef-touch-icon.png: the mark on an opaque square, for
 *   /apple-touch-icon.png. iOS paints transparency black, which swallows
 *   the dark half of the mark, so this one must never be transparent.
 *
 * Run: bun run scripts/render-icons.ts
 */
import { Resvg } from "@resvg/resvg-js";

const svg = await Bun.file(new URL("../public/reef.svg", import.meta.url)).text();

const SIZE = 180;
/** The mark's share of the touch icon; the rest is room around it. */
const MARK = 0.62;
const GROUND = "#fafafa";

const inset = (SIZE * (1 - MARK)) / 2;
const span = SIZE * MARK;
const touch = `<svg xmlns="http://www.w3.org/2000/svg" width="${SIZE}" height="${SIZE}" viewBox="0 0 ${SIZE} ${SIZE}">
  <rect width="${SIZE}" height="${SIZE}" fill="${GROUND}"/>
  ${svg.replace("<svg ", `<svg x="${inset}" y="${inset}" width="${span}" height="${span}" `)}
</svg>`;

for (const { out, source } of [
  { out: "../public/reef-icon.png", source: svg },
  { out: "../public/reef-touch-icon.png", source: touch },
]) {
  const png = new Resvg(source, { fitTo: { mode: "width", value: SIZE } }).render().asPng();
  await Bun.write(new URL(out, import.meta.url), png);
  console.log(`${out}: ${png.length} bytes at ${SIZE}px`);
}
