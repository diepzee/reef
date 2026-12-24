/** Unit tests for the viewer's origin parsing and srcdoc generation. */

import { expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { buildSrcdoc } from "./srcdoc";
import { readAppOrigin } from "./viewer";

function docWithMeta(content: string | null): Document {
  const html =
    content === null
      ? "<!doctype html><html><head></head><body></body></html>"
      : `<!doctype html><html><head><meta name="reef-app-origin" content="${content}"></head><body></body></html>`;
  return new window.DOMParser().parseFromString(html, "text/html");
}

test("viewer/index.html holds the reef-app-origin placeholder exactly once", () => {
  const html = readFileSync(join(import.meta.dir, "index.html"), "utf8");
  const tag = '<meta name="reef-app-origin" content="__REEF_APP_ORIGIN__">';
  expect(html.split(tag).length - 1).toBe(1);
});

test("readAppOrigin accepts only a clean http/https origin and refuses the placeholder", () => {
  expect(readAppOrigin(docWithMeta("https://reefwith.me"))).toBe("https://reefwith.me");
  expect(readAppOrigin(docWithMeta("http://localhost:8000"))).toBe("http://localhost:8000");

  for (const bad of [
    null,
    "",
    "__REEF_APP_ORIGIN__",
    "https://reefwith.me/app",
    "https://reefwith.me/",
    "javascript:alert(1)",
    "null",
  ]) {
    expect(readAppOrigin(docWithMeta(bad))).toBeNull();
  }
});

test("each kind loads only the libraries it needs", () => {
  const origin = "https://view.reefwith.me";
  const htmlDoc = buildSrcdoc("html", "<h1>Hi</h1>", "light", origin, "tok1");
  expect(htmlDoc).not.toContain("/lib/");
  expect(htmlDoc).toContain("Content-Security-Policy");
  expect(htmlDoc).toContain("connect-src 'none'");

  const mermaidDoc = buildSrcdoc("mermaid", "graph TD; A-->B;", "dark", origin, "tok2");
  expect(mermaidDoc).toContain(`${origin}/lib/mermaid.js`);
  expect(mermaidDoc).toContain('securityLevel: "strict"');
  expect(mermaidDoc).not.toContain(`${origin}/lib/react.js`);
  expect(mermaidDoc).not.toContain("A-->B");

  const reactDoc = buildSrcdoc("react", "export default () => <div/>", "dark", origin, "tok3");
  expect(reactDoc).toContain(`${origin}/lib/tailwind.js`);
  expect(reactDoc).toContain(`${origin}/lib/react.js`);
  expect(reactDoc).toContain(`${origin}/lib/sucrase.js`);
  expect(reactDoc).not.toContain(`${origin}/lib/mermaid.js`);
  expect(reactDoc).not.toContain("export default");
  expect(reactDoc).toContain("window.storage");
});

test("keepsData=true tightens HTML meta CSP to drop CDN sites and enables window.storage", () => {
  const origin = "https://view.reefwith.me";
  const htmlData = buildSrcdoc("html", "<script>window.storage.get('a')</script>", "light", origin, "tok4", true);
  expect(htmlData).not.toContain("cdnjs.cloudflare.com");
  expect(htmlData).not.toContain("cdn.jsdelivr.net");
  expect(htmlData).toContain("window.storage");
  // window.storage shim must appear BEFORE the artifact's own first script.
  expect(htmlData.indexOf("window.storage")).toBeLessThan(
    htmlData.indexOf("window.storage.get('a')"),
  );
});
