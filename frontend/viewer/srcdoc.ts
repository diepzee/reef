/**
 * Build the `srcdoc` HTML for each artifact kind rendered in the locked inner frame.
 *
 * `mermaid` and `react` receive the artifact source over `postMessage` once their
 * inner frame is ready, so untrusted source never enters the HTML parser. `html`
 * goes into `srcdoc` directly with a tightening CSP meta tag (removing `/lib/`
 * since plain HTML does not use Reef's libraries) and a small observer script
 * captured before the artifact's own scripts run.
 */

export type ViewerKind = "html" | "mermaid" | "react";
export type Theme = "light" | "dark";

/**
 * Tightening policy for `html` artifacts: identical to `/frame`'s header except
 * `<view origin>/lib/` is removed from `script-src`, so a hostile web page
 * cannot even probe the viewer's library files.
 */
const HTML_META_CSP = [
  "default-src 'none'",
  "script-src 'unsafe-inline' 'unsafe-eval' blob: https://cdnjs.cloudflare.com https://cdn.jsdelivr.net",
  "style-src 'unsafe-inline' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net",
  "font-src data: https://cdnjs.cloudflare.com https://cdn.jsdelivr.net",
  "img-src data: blob:",
  "media-src data: blob:",
  "connect-src 'none'",
  "frame-src 'none'",
  "form-action 'none'",
  "base-uri 'none'",
].join("; ");

/** Escape a string for safe embedding inside an inline `<script>` string literal. */
function jsString(value: string): string {
  return JSON.stringify(value)
    .replace(/</g, "\\u003c")
    .replace(/>/g, "\\u003e")
    .replace(/&/g, "\\u0026")
    .replace(/\u2028/g, "\\u2028")
    .replace(/\u2029/g, "\\u2029");
}

function formatErrorSnippet(): string {
  return `
function errText(e) {
  if (!e) return "An error occurred while running this artifact.";
  if (typeof e === "string") return e;
  if (e.message) return String(e.message);
  try { return String(e); } catch (_) { return "An error occurred while running this artifact."; }
}`;
}

/**
 * Shared height-reporting logic for `html` and `react` inner frames.
 *
 * Rule: if the viewport height changed at the same viewport width and the
 * measured content height moved in the same direction, the layout is following
 * the viewport (such as `min-height: 100vh` or `min-h-screen`) rather than
 * having a fixed height of its own — skip posting that height so the frame and
 * content do not chase each other forever.
 */
function heightReporterSnippet(): string {
  return `
var lastPosted = -1;
var prevInnerH = null;
var prevInnerW = null;
var prevContent = null;
function reportHeight(h) {
  if (!Number.isFinite(h) || h < 0) return;
  var curH = window.innerHeight;
  var curW = window.innerWidth;
  if (prevInnerH !== null) {
    var dv = curH - prevInnerH;
    var dc = h - prevContent;
    var sameWidth = curW === prevInnerW;
    prevInnerH = curH;
    prevInnerW = curW;
    prevContent = h;
    if (sameWidth && dv !== 0 && ((dv > 0 && dc > 0) || (dv < 0 && dc < 0))) {
      return;
    }
  } else {
    prevInnerH = curH;
    prevInnerW = curW;
    prevContent = h;
  }
  var clamped = Math.min(20000, Math.ceil(h));
  if (clamped !== lastPosted) {
    lastPosted = clamped;
    post({ type: "reef:inner:height", token: token, height: clamped }, "*");
  }
}`;
}

function buildHtmlSrcdoc(source: string, theme: Theme, token: string): string {
  const observerScript = `<script>(function(){
document.documentElement.setAttribute("data-theme", ${jsString(theme)});
var post = window.parent.postMessage.bind(window.parent);
var token = ${jsString(token)};
var scheduled = false;
${formatErrorSnippet()}
${heightReporterSnippet()}
function reportError(msg) {
  post({ type: "reef:inner:failed", token: token, message: String(msg || "An error occurred.").slice(0, 500) }, "*");
}
window.addEventListener("error", function(ev) {
  var msg = (ev && (ev.message || (ev.error && errText(ev.error)))) || "Script error.";
  reportError(msg);
});
window.addEventListener("unhandledrejection", function(ev) {
  reportError(errText(ev && ev.reason));
});
function measure() {
  scheduled = false;
  var body = document.body;
  if (!body) return;
  var style = window.getComputedStyle ? getComputedStyle(body) : null;
  var mt = style ? parseFloat(style.marginTop) || 0 : 0;
  var mb = style ? parseFloat(style.marginBottom) || 0 : 0;
  var h = Math.ceil(Math.max(body.offsetHeight + mt + mb, body.scrollHeight));
  reportHeight(h);
}
function queueMeasure() {
  if (scheduled) return;
  scheduled = true;
  (window.requestAnimationFrame || setTimeout)(measure, 0);
}
function attach() {
  document.documentElement.setAttribute("data-theme", ${jsString(theme)});
  if (document.body && typeof ResizeObserver === "function") {
    new ResizeObserver(queueMeasure).observe(document.body);
  }
  queueMeasure();
}
if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", attach);
} else {
  attach();
}
window.addEventListener("load", queueMeasure);
})();</script>`;

  const injected = [
    `<meta http-equiv="Content-Security-Policy" content="${HTML_META_CSP}">`,
    `<meta name="referrer" content="no-referrer">`,
    `<meta http-equiv="x-dns-prefetch-control" content="off">`,
    `<style>:root{color-scheme:${theme};}</style>`,
    observerScript,
  ].join("");

  const headMatch = /<head\b[^>]*>/i.exec(source);
  if (headMatch) {
    const at = headMatch.index + headMatch[0].length;
    return source.slice(0, at) + injected + source.slice(at);
  }
  const htmlMatch = /<html\b[^>]*>/i.exec(source);
  if (htmlMatch) {
    const at = htmlMatch.index + htmlMatch[0].length;
    return source.slice(0, at) + `<head>${injected}</head>` + source.slice(at);
  }
  const doctypeMatch = /^\s*<!doctype[^>]*>/i.exec(source);
  if (doctypeMatch) {
    const at = doctypeMatch.index + doctypeMatch[0].length;
    return source.slice(0, at) + `<head>${injected}</head>` + source.slice(at);
  }
  return `<!doctype html><html data-theme="${theme}"><head><meta charset="utf-8">${injected}</head><body>${source}</body></html>`;
}

function buildMermaidSrcdoc(theme: Theme, viewOrigin: string, token: string): string {
  const isDark = theme === "dark";
  const bg = isDark ? "#0a0a0a" : "#ffffff";
  const fg = isDark ? "#ededed" : "#0a0a0a";
  return `<!doctype html>
<html lang="en" data-theme="${theme}">
<head>
<meta charset="utf-8">
<meta name="referrer" content="no-referrer">
<meta http-equiv="x-dns-prefetch-control" content="off">
<style>
  :root { color-scheme: ${theme}; }
  html, body {
    margin: 0;
    padding: 0;
    background: ${bg};
    color: ${fg};
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }
  #root {
    padding: 16px;
    box-sizing: border-box;
    overflow-x: auto;
  }
  #root svg {
    display: block;
    max-width: 100%;
    height: auto;
    margin: 0 auto;
  }
</style>
<script src="${viewOrigin}/lib/mermaid.js"></script>
</head>
<body>
<div id="root"></div>
<script>(function(){
var post = window.parent.postMessage.bind(window.parent);
var token = ${jsString(token)};
var handled = false;
var lastHeight = -1;
${formatErrorSnippet()}
function reportError(msg) {
  post({ type: "reef:inner:failed", token: token, message: String(msg || "Could not draw this diagram.").slice(0, 500) }, "*");
}
function measure() {
  var root = document.getElementById("root");
  if (!root) return;
  var h = Math.ceil(root.getBoundingClientRect().height);
  if (Number.isFinite(h) && h >= 0 && h !== lastHeight) {
    lastHeight = h;
    post({ type: "reef:inner:height", token: token, height: Math.min(20000, h) }, "*");
  }
}
window.addEventListener("error", function(ev) {
  reportError((ev && (ev.message || (ev.error && errText(ev.error)))) || "Could not draw this diagram.");
});
window.addEventListener("unhandledrejection", function(ev) {
  reportError(errText(ev && ev.reason));
});
window.addEventListener("message", function(ev) {
  if (ev.source !== window.parent) return;
  var data = ev.data;
  if (!data || data.type !== "reef:inner:render" || data.token !== token || handled) return;
  handled = true;
  if (!window.mermaid || typeof window.mermaid.render !== "function") {
    reportError("Diagram library failed to load.");
    return;
  }
  var mTheme = data.theme === "dark" ? "dark" : "default";
  try {
    window.mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      theme: mTheme,
      suppressErrorRendering: true,
    });
  } catch (err) {
    reportError("Could not start diagram renderer: " + errText(err));
    return;
  }
  Promise.resolve()
    .then(function() { return window.mermaid.render("reef-mermaid-svg", String(data.source || "")); })
    .then(function(res) {
      var root = document.getElementById("root");
      if (!root) return;
      root.innerHTML = res.svg;
      if (typeof res.bindFunctions === "function") res.bindFunctions(root);
      if (typeof ResizeObserver === "function") new ResizeObserver(measure).observe(root);
      measure();
      setTimeout(measure, 50);
    })
    .catch(function(err) {
      reportError("Could not draw this diagram: " + errText(err));
    });
});
post({ type: "reef:inner:ready", token: token }, "*");
})();</script>
</body>
</html>`;
}

function buildReactSrcdoc(theme: Theme, viewOrigin: string, token: string): string {
  const isDark = theme === "dark";
  const bg = isDark ? "#0a0a0a" : "#ffffff";
  const fg = isDark ? "#ededed" : "#0a0a0a";
  return `<!doctype html>
<html lang="en" class="${isDark ? "dark" : ""}" data-theme="${theme}">
<head>
<meta charset="utf-8">
<meta name="referrer" content="no-referrer">
<meta http-equiv="x-dns-prefetch-control" content="off">
<style type="text/tailwindcss">
  @custom-variant dark (&:where(.dark, .dark *));
</style>
<style>
  :root { color-scheme: ${theme}; }
  html, body {
    margin: 0;
    padding: 0;
    background: ${bg};
    color: ${fg};
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }
  #root {
    display: flow-root;
    min-height: 1px;
  }
</style>
<script src="${viewOrigin}/lib/tailwind.js"></script>
<script src="${viewOrigin}/lib/react.js"></script>
<script src="${viewOrigin}/lib/sucrase.js"></script>
</head>
<body>
<div id="root"></div>
<script>(function(){
var post = window.parent.postMessage.bind(window.parent);
var token = ${jsString(token)};
var viewOrigin = ${jsString(viewOrigin)};
var handled = false;
var scheduled = false;
var OPTIONAL_LIBS = {
  "recharts": viewOrigin + "/lib/recharts.js",
  "lucide-react": viewOrigin + "/lib/lucide-react.js",
};
${formatErrorSnippet()}
${heightReporterSnippet()}
function reportError(msg) {
  post({ type: "reef:inner:failed", token: token, message: String(msg || "Could not run this component.").slice(0, 500) }, "*");
}
function measure() {
  scheduled = false;
  var root = document.getElementById("root");
  if (!root) return;
  var h = Math.ceil(Math.max(root.getBoundingClientRect().height, root.scrollHeight));
  reportHeight(h);
}
function queueMeasure() {
  if (scheduled) return;
  scheduled = true;
  (window.requestAnimationFrame || setTimeout)(measure, 0);
}
window.addEventListener("error", function(ev) {
  reportError((ev && (ev.message || (ev.error && errText(ev.error)))) || "Could not run this component.");
});
window.addEventListener("unhandledrejection", function(ev) {
  reportError(errText(ev && ev.reason));
});
function loadScript(src) {
  return new Promise(function(resolve, reject) {
    var s = document.createElement("script");
    s.src = src;
    s.onload = function() { resolve(); };
    s.onerror = function() { reject(new Error("Could not load library from " + src)); };
    document.head.appendChild(s);
  });
}
function neededOptionalLibs(compiledCode) {
  var needed = [];
  var re = /\\brequire\\(\\s*["']([^"']+)["']\\s*\\)/g;
  var match;
  while ((match = re.exec(compiledCode)) !== null) {
    var spec = match[1];
    if (Object.prototype.hasOwnProperty.call(OPTIONAL_LIBS, spec) && needed.indexOf(spec) === -1) {
      needed.push(spec);
    }
  }
  return needed;
}
function runComponent(source) {
  var sucrase = window.__reefSucrase;
  var libs = window.__reefLibs;
  if (!sucrase || !libs || !libs["react"] || !libs["react-dom/client"]) {
    reportError("Component libraries failed to load.");
    return;
  }
  var compiled;
  try {
    compiled = sucrase.transform(source, {
      transforms: ["typescript", "jsx", "imports"],
      jsxRuntime: "automatic",
      production: true,
    });
  } catch (err) {
    reportError("Could not compile this component: " + errText(err));
    return;
  }
  var toLoad = neededOptionalLibs(compiled.code);
  Promise.all(toLoad.map(function(name) { return loadScript(OPTIONAL_LIBS[name]); }))
    .then(function() {
      function customRequire(spec) {
        if (Object.prototype.hasOwnProperty.call(libs, spec)) {
          return libs[spec];
        }
        throw new Error('Unknown import "' + spec + '". Only react, react-dom, recharts and lucide-react are available.');
      }
      var mod = { exports: {} };
      var React = libs["react"].default;
      var ReactDOMClient = libs["react-dom/client"];
      try {
        var fn = new Function("require", "exports", "module", "React", compiled.code);
        fn(customRequire, mod.exports, mod, React);
      } catch (err) {
        reportError(errText(err));
        return;
      }
      var Component = mod.exports && mod.exports.default;
      var isRenderable = typeof Component === "function" ||
        (typeof Component === "object" && Component !== null && "$$typeof" in Component);
      if (!isRenderable) {
        reportError("This component has no default export to show.");
        return;
      }
      function ErrorBoundary(props) {
        React.Component.call(this, props);
        this.state = { failed: false };
      }
      ErrorBoundary.prototype = Object.create(React.Component.prototype);
      ErrorBoundary.prototype.constructor = ErrorBoundary;
      ErrorBoundary.getDerivedStateFromError = function() { return { failed: true }; };
      ErrorBoundary.prototype.componentDidCatch = function(err) {
        reportError(errText(err));
      };
      ErrorBoundary.prototype.render = function() {
        return this.state.failed ? null : this.props.children;
      };
      var root = document.getElementById("root");
      if (!root) return;
      ReactDOMClient.createRoot(root).render(
        React.createElement(ErrorBoundary, null, React.createElement(Component))
      );
      // Wait for Tailwind's runtime to inject styles for the mounted classes before
      // starting ResizeObserver, so a min-h-screen component does not shrink to its
      // unstyled text height on the first frame.
      var started = false;
      var styleObs = null;
      function startMeasuring() {
        if (started) return;
        started = true;
        if (styleObs) styleObs.disconnect();
        if (typeof ResizeObserver === "function") {
          new ResizeObserver(queueMeasure).observe(root);
        }
        queueMeasure();
      }
      var styles = document.head.querySelectorAll("style");
      var twStyle = styles.length ? styles[styles.length - 1] : null;
      if (twStyle && typeof MutationObserver === "function") {
        styleObs = new MutationObserver(function() {
          if (twStyle.textContent && twStyle.textContent.length > 0) startMeasuring();
        });
        styleObs.observe(twStyle, { childList: true, characterData: true, subtree: true });
      }
      setTimeout(startMeasuring, 120);
    })
    .catch(function(err) {
      reportError(errText(err));
    });
}
window.addEventListener("message", function(ev) {
  if (ev.source !== window.parent) return;
  var data = ev.data;
  if (!data || data.type !== "reef:inner:render" || data.token !== token || handled) return;
  handled = true;
  runComponent(String(data.source || ""));
});
post({ type: "reef:inner:ready", token: token }, "*");
})();</script>
</body>
</html>`;
}

export function buildSrcdoc(
  kind: ViewerKind,
  source: string,
  theme: Theme,
  viewOrigin: string,
  token: string,
): string {
  if (kind === "html") return buildHtmlSrcdoc(source, theme, token);
  if (kind === "mermaid") return buildMermaidSrcdoc(theme, viewOrigin, token);
  return buildReactSrcdoc(theme, viewOrigin, token);
}
