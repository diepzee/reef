/**
 * Build the public shared-artifact page into `frontend/dist-share/`.
 *
 * Output layout:
 * - `dist-share/index.html` — served at `GET /a`, with zero inline scripts or
 *   styles so strict `script-src 'self'; style-src 'self'` policies hold.
 * - `dist-share/assets/` — served under `GET /a/assets/`, containing hashed JS,
 *   CSS, and self-hosted fonts referenced by `tokens.css`.
 */

import { copyFileSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { basename, join, resolve } from "node:path";

const ROOT = resolve(import.meta.dir, "..");
const OUT = join(ROOT, "dist-share");
const ASSETS = join(OUT, "assets");

rmSync(OUT, { recursive: true, force: true });
mkdirSync(ASSETS, { recursive: true });

// Copy self-hosted fonts so `font-src 'self'` works without `data:` URLs.
const fontsDir = join(ROOT, "src", "fonts");
for (const font of readdirSync(fontsDir)) {
  if (font.endsWith(".woff2")) {
    copyFileSync(join(fontsDir, font), join(ASSETS, font));
  }
}

const result = await Bun.build({
  entrypoints: [join(ROOT, "share", "main.tsx")],
  outdir: ASSETS,
  naming: {
    entry: "share-[hash].[ext]",
    asset: "[name]-[hash].[ext]",
  },
  publicPath: "/a/assets/",
  target: "browser",
  minify: true,
  define: {
    "process.env.NODE_ENV": '"production"',
  },
  plugins: [
    {
      name: "external-share-fonts",
      setup(build) {
        build.onResolve({ filter: /\.woff2$/ }, (args) => ({
          path: `/a/assets/${basename(args.path)}`,
          external: true,
        }));
      },
    },
  ],
});

if (!result.success) {
  for (const log of result.logs) console.error(log);
  throw new Error("Failed to build public share page");
}

const jsOut = result.outputs.find((o) => o.kind === "entry-point" && o.path.endsWith(".js"));
const cssOut = result.outputs.find((o) => o.path.endsWith(".css"));
if (!jsOut || !cssOut) {
  throw new Error("Expected both JS and CSS outputs for public share page");
}

// Point font URLs at `/a/assets/<font>.woff2` so they resolve under `GET /a`.
const cssText = readFileSync(cssOut.path, "utf8").replaceAll("url(./fonts/", "url(/a/assets/");
writeFileSync(cssOut.path, cssText, "utf8");

const template = readFileSync(join(ROOT, "share", "index.html"), "utf8");
const html = template
  .replace("/a/assets/share.css", `/a/assets/${basename(cssOut.path)}`)
  .replace("/a/assets/share.js", `/a/assets/${basename(jsOut.path)}`);

// Guard against regressions that would break `script-src 'self'; style-src 'self'`.
if (/<style\b/i.test(html) || /\sstyle=/i.test(html)) {
  throw new Error("dist-share/index.html must contain no inline styles");
}
const inlineScripts = [...html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)].filter(
  ([, attrs, body]) => !/\bsrc=/i.test(attrs ?? "") || (body ?? "").trim().length > 0,
);
if (inlineScripts.length > 0) {
  throw new Error("dist-share/index.html must contain no inline scripts");
}

writeFileSync(join(OUT, "index.html"), html, "utf8");
console.log("built public share page into dist-share/");
