/**
 * Build the isolated artifact viewer into `frontend/dist-view/`.
 *
 * Output layout:
 * - `dist-view/index.html` — copied verbatim so `<meta name="reef-app-origin" content="__REEF_APP_ORIGIN__">`
 *   stays exact and single-occurrence for the server to replace per response.
 * - `dist-view/lib/viewer.js` — viewer shell script.
 * - `dist-view/lib/mermaid.js` — pinned Mermaid UMD/IIFE bundle.
 * - `dist-view/lib/tailwind.js` — pinned Tailwind v4 browser runtime.
 * - `dist-view/lib/react.js` — pinned React + ReactDOM runtime.
 * - `dist-view/lib/sucrase.js` — pinned TSX/JSX compiler.
 * - `dist-view/lib/recharts.js` — pinned Recharts, sharing the `react.js` instance.
 * - `dist-view/lib/lucide-react.js` — pinned Lucide icons, sharing the `react.js` instance.
 */

import type { BunPlugin } from "bun";
import { copyFileSync, mkdirSync, readFileSync, rmSync } from "node:fs";
import { join, resolve } from "node:path";

const ROOT = resolve(import.meta.dir, "..");
const OUT = join(ROOT, "dist-view");
const LIB = join(OUT, "lib");

const REACT_SHIM_TARGETS = new Set([
  "react",
  "react/jsx-runtime",
  "react/jsx-dev-runtime",
  "react-dom",
  "react-dom/client",
]);

/**
 * Redirect imports of React and ReactDOM inside optional libraries (recharts,
 * lucide-react) to the single runtime loaded by `/lib/react.js`, so hooks and
 * context share one React instance inside the inner frame.
 */
function sharedReactPlugin(): BunPlugin {
  return {
    name: "reef-shared-react",
    setup(build) {
      build.onResolve(
        { filter: /^react(-dom)?(\/(client|jsx-runtime|jsx-dev-runtime))?$/ },
        (args) => {
          if (!REACT_SHIM_TARGETS.has(args.path)) return undefined;
          return { path: args.path, namespace: "reef-shared-react" };
        },
      );
      build.onLoad({ filter: /.*/, namespace: "reef-shared-react" }, (args) => ({
        contents: `module.exports = window.__reefLibs[${JSON.stringify(args.path)}];`,
        loader: "js",
      }));
    },
  };
}

async function bundle(entry: string, outName: string, plugins: BunPlugin[] = []) {
  const result = await Bun.build({
    entrypoints: [entry],
    outdir: LIB,
    naming: outName,
    target: "browser",
    format: "iife",
    minify: true,
    define: {
      "process.env.NODE_ENV": '"production"',
    },
    plugins,
  });
  if (!result.success) {
    for (const log of result.logs) console.error(log);
    throw new Error(`Failed to build ${outName}`);
  }
}

rmSync(OUT, { recursive: true, force: true });
mkdirSync(LIB, { recursive: true });

// Keep index.html verbatim so the origin placeholder stays exact.
const htmlSrc = join(ROOT, "viewer", "index.html");
const htmlDst = join(OUT, "index.html");
copyFileSync(htmlSrc, htmlDst);

const html = readFileSync(htmlDst, "utf8");
const placeholder = '<meta name="reef-app-origin" content="__REEF_APP_ORIGIN__">';
if (html.split(placeholder).length - 1 !== 1) {
  throw new Error("dist-view/index.html must contain the reef-app-origin placeholder exactly once");
}

// Prebuilt pinned single-file bundles from node_modules.
copyFileSync(
  join(ROOT, "node_modules", "mermaid", "dist", "mermaid.min.js"),
  join(LIB, "mermaid.js"),
);
copyFileSync(
  join(ROOT, "node_modules", "@tailwindcss", "browser", "dist", "index.global.js"),
  join(LIB, "tailwind.js"),
);

// Bundled pinned libraries and viewer shell.
await bundle(join(ROOT, "viewer", "viewer.ts"), "viewer.js");
await bundle(join(ROOT, "viewer", "entries", "react.ts"), "react.js");
await bundle(join(ROOT, "viewer", "entries", "sucrase.ts"), "sucrase.js");
await bundle(join(ROOT, "viewer", "entries", "recharts.ts"), "recharts.js", [sharedReactPlugin()]);
await bundle(join(ROOT, "viewer", "entries", "lucide-react.ts"), "lucide-react.js", [
  sharedReactPlugin(),
]);

console.log("built viewer into dist-view/");
