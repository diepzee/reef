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

/**
 * Stricter policy for `html` artifacts that keep data: leaves out both library
 * CDNs as well as `/lib/`, matching `/frame/data`.
 */
const HTML_DATA_META_CSP = [
  "default-src 'none'",
  "script-src 'unsafe-inline' 'unsafe-eval' blob:",
  "style-src 'unsafe-inline'",
  "font-src data:",
  "img-src data: blob:",
  "media-src data: blob:",
  "connect-src 'none'",
  "frame-src 'none'",
  "form-action 'none'",
  "base-uri 'none'",
].join("; ");

/**
 * Choose the canvas an artifact is drawn on.
 *
 * Most pages set some colours and trust a white canvas for the rest, so they
 * get one, whatever theme the reader uses. Only a source that says something
 * about dark mode follows the reader. Diagrams take their colours from us.
 */
export function canvasTheme(kind: ViewerKind, source: string, theme: Theme): Theme {
  if (kind === "mermaid") return theme;
  return /color-scheme|data-theme|\bdark:|\.dark\b/.test(source) ? theme : "light";
}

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
 * What both `html` and `react` frames do beside drawing: report their height,
 * handle links, and name what was blocked.
 *
 * Height: content that moves together with a resize of the frame follows the
 * frame (`min-height: 100vh`), so that height is noted and not reported, or the
 * two would chase each other forever. It is measured in the resize event itself,
 * so that a later change of the content is never mistaken for it.
 *
 * Forms: one that nobody handles would blank the artifact in Chromium.
 *
 * Links: `#part` would leave `srcdoc`, and another site is blocked and would
 * replace the artifact with an error page.
 */
function sharedFrameSnippet(keepsData: boolean): string {
  const cspNote = keepsData
    ? ". Artifacts that keep data cannot load anything from outside."
    : ". Scripts and styles may come from cdnjs.cloudflare.com and cdn.jsdelivr.net.";
  return `
var lastPosted = -1;
var seenHeight = null;
var frameHeight = window.innerHeight;
var frameWidth = window.innerWidth;
function reportHeight(h) {
  if (!Number.isFinite(h) || h < 0 || h === seenHeight) return;
  seenHeight = h;
  var clamped = Math.min(20000, Math.ceil(h));
  if (clamped !== lastPosted) {
    lastPosted = clamped;
    post({ type: "reef:inner:height", token: token, height: clamped }, "*");
  }
}
window.addEventListener("resize", function() {
  var grown = window.innerHeight - frameHeight;
  var sameWidth = window.innerWidth === frameWidth;
  frameHeight = window.innerHeight;
  frameWidth = window.innerWidth;
  var h = contentHeight();
  if (h === null || seenHeight === null) return;
  if (sameWidth && grown * (h - seenHeight) > 0) seenHeight = h;
  else reportHeight(h);
});
function isHarmless(msg) {
  return /^ResizeObserver loop/.test(String(msg || ""));
}
document.addEventListener("securitypolicyviolation", function(ev) {
  if (!/^(script|style)-src/.test(ev.effectiveDirective) || !/^https?:/.test(ev.blockedURI)) return;
  reportError("Reef does not load " + ev.blockedURI + ${jsString(cspNote)});
});
window.addEventListener("submit", function(ev) {
  if (ev.defaultPrevented) return;
  ev.preventDefault();
  reportError("This form cannot send anything from here.");
});
window.addEventListener("click", function(ev) {
  var link = ev.target && ev.target.closest ? ev.target.closest("a[href]") : null;
  if (ev.defaultPrevented || !link) return;
  var href = link.getAttribute("href");
  if (href.charAt(0) === "#") {
    ev.preventDefault();
    var id = href.slice(1);
    try { id = decodeURIComponent(id); } catch (_) {}
    var part = id ? document.getElementById(id) : document.documentElement;
    if (part) part.scrollIntoView();
  } else if (/^https?:/i.test(href)) {
    ev.preventDefault();
    reportError("This link goes to another site. Copy it to open it: " + href);
  }
});`;
}

/**
 * Define `window.storage` before any artifact script runs.
 *
 * When `keepsData` is false, every call rejects with a plain-language Error.
 * When `keepsData` is true, calls validate arguments and forward to the viewer
 * frame over `postMessage`, resolving or rejecting on the matching reply.
 */
function storageShimSnippet(keepsData: boolean): string {
  if (!keepsData) {
    return `
(function() {
  function disabled() {
    return Promise.reject(new Error("This artifact does not keep data."));
  }
  window.storage = Object.freeze({
    get: disabled,
    set: disabled,
    delete: disabled,
    list: disabled,
  });
})();`;
  }
  return `
(function() {
  var BAD_KEY = /[\\s/\\\\'"]/;
  var pending = Object.create(null);
  var seq = 0;
  var enc = typeof TextEncoder === "function" ? new TextEncoder() : null;
  function byteLen(s) {
    return enc ? enc.encode(s).byteLength : s.length;
  }
  function checkKey(key) {
    if (typeof key !== "string" || key.length === 0 || key.length > 200) {
      return "A key must be 1 to 200 characters.";
    }
    if (BAD_KEY.test(key)) {
      return "A key cannot contain spaces, slashes, or quotes.";
    }
    return null;
  }
  function checkPrefix(prefix) {
    if (typeof prefix !== "string" || prefix.length > 200) {
      return "A prefix must be at most 200 characters.";
    }
    if (BAD_KEY.test(prefix)) {
      return "A prefix cannot contain spaces, slashes, or quotes.";
    }
    return null;
  }
  window.addEventListener("message", function(ev) {
    if (ev.source !== window.parent) return;
    var data = ev.data;
    if (!data || data.type !== "reef:inner:storage:result" || data.token !== token) return;
    var id = data.id;
    var waiter = typeof id === "string" ? pending[id] : null;
    if (!waiter) return;
    delete pending[id];
    if (data.ok) {
      waiter.resolve(data.result);
    } else {
      waiter.reject(new Error(String(data.message || "Could not complete storage request.")));
    }
  });
  function call(op, key, value, prefix, shared) {
    var isShared = shared === undefined ? false : Boolean(shared);
    if (op === "list") {
      var p = prefix === undefined || prefix === null ? "" : prefix;
      var pErr = checkPrefix(p);
      if (pErr) return Promise.reject(new Error(pErr));
      prefix = p;
    } else {
      var kErr = checkKey(key);
      if (kErr) return Promise.reject(new Error(kErr));
      if (op === "set") {
        if (typeof value !== "string") return Promise.reject(new Error("A saved value must be text."));
        if (byteLen(value) > 100000) {
          return Promise.reject(new Error("This value is too large to save (maximum 100,000 bytes)."));
        }
      }
    }
    return new Promise(function(resolve, reject) {
      var id = "s" + (++seq);
      pending[id] = { resolve: resolve, reject: reject };
      post({
        type: "reef:inner:storage",
        token: token,
        id: id,
        op: op,
        key: key,
        value: value,
        prefix: prefix,
        shared: isShared,
      }, "*");
    });
  }
  window.storage = Object.freeze({
    get: function(key, shared) { return call("get", key, undefined, undefined, shared); },
    set: function(key, value, shared) { return call("set", key, value, undefined, shared); },
    delete: function(key, shared) { return call("delete", key, undefined, undefined, shared); },
    list: function(prefix, shared) { return call("list", undefined, undefined, prefix, shared); },
  });
})();`;
}

function buildHtmlSrcdoc(source: string, theme: Theme, token: string, keepsData: boolean): string {
  const observerScript = `<script>(function(){
document.documentElement.setAttribute("data-theme", ${jsString(theme)});
var post = window.parent.postMessage.bind(window.parent);
var token = ${jsString(token)};
var scheduled = false;
${formatErrorSnippet()}
${sharedFrameSnippet(keepsData)}
${storageShimSnippet(keepsData)}
function reportError(msg) {
  post({ type: "reef:inner:failed", token: token, message: String(msg || "An error occurred.").slice(0, 500) }, "*");
}
window.addEventListener("error", function(ev) {
  var msg = (ev && (ev.message || (ev.error && errText(ev.error)))) || "Script error.";
  if (!isHarmless(msg)) reportError(msg);
});
window.addEventListener("unhandledrejection", function(ev) {
  reportError(errText(ev && ev.reason));
});
function contentHeight() {
  var body = document.body;
  if (!body) return null;
  var style = window.getComputedStyle ? getComputedStyle(body) : null;
  var mt = style ? parseFloat(style.marginTop) || 0 : 0;
  var mb = style ? parseFloat(style.marginBottom) || 0 : 0;
  return Math.ceil(Math.max(body.offsetHeight + mt + mb, body.scrollHeight));
}
function measure() {
  scheduled = false;
  var h = contentHeight();
  if (h !== null) reportHeight(h);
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
    `<meta http-equiv="Content-Security-Policy" content="${keepsData ? HTML_DATA_META_CSP : HTML_META_CSP}">`,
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
    // A picture with HTML labels cannot be turned into a PNG in Safari.
    window.mermaid.initialize(Object.assign(data.image === true ? { htmlLabels: false } : {}, {
      startOnLoad: false,
      securityLevel: "strict",
      theme: mTheme,
      suppressErrorRendering: true,
    }));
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
      if (data.image === true) {
        var drawn = root.querySelector("svg");
        post({
          type: "reef:inner:image",
          token: token,
          svg: drawn ? new XMLSerializer().serializeToString(drawn) : "",
        }, "*");
        return;
      }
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

function buildReactSrcdoc(theme: Theme, viewOrigin: string, token: string, keepsData: boolean): string {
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
${sharedFrameSnippet(keepsData)}
${storageShimSnippet(keepsData)}
function reportError(msg) {
  post({ type: "reef:inner:failed", token: token, message: String(msg || "Could not run this component.").slice(0, 500) }, "*");
}
function contentHeight() {
  var root = document.getElementById("root");
  return root ? Math.ceil(Math.max(root.getBoundingClientRect().height, root.scrollHeight)) : null;
}
function measure() {
  scheduled = false;
  var h = contentHeight();
  if (h !== null) reportHeight(h);
}
function queueMeasure() {
  if (scheduled) return;
  scheduled = true;
  (window.requestAnimationFrame || setTimeout)(measure, 0);
}
window.addEventListener("error", function(ev) {
  var msg = (ev && (ev.message || (ev.error && errText(ev.error)))) || "Could not run this component.";
  if (!isHarmless(msg)) reportError(msg);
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
  keepsData = false,
): string {
  const canvas = canvasTheme(kind, source, theme);
  if (kind === "html") return buildHtmlSrcdoc(source, canvas, token, keepsData);
  if (kind === "mermaid") return buildMermaidSrcdoc(canvas, viewOrigin, token);
  return buildReactSrcdoc(canvas, viewOrigin, token, keepsData);
}
