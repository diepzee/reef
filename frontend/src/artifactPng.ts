/**
 * An image or diagram as a PNG, made in this browser.
 *
 * The SVG is somebody else's, so it is only ever drawn through an `<img>`,
 * where no script runs and nothing loads from outside. A diagram is first
 * drawn by the viewer, in the same locked frame as its preview, and comes back
 * as text that is treated the same way.
 */

import { namedSvg, svgImage } from "./artifactSvg";

/** Sharp on a dense screen, and within what every browser can draw. */
const SCALE = 2;
const MAX_SIDE = 8_000;
const MAX_PIXELS = 16_000_000;
const DIAGRAM_MS = 20_000;

function pixels(value: string | null): number | null {
  const found = /^\s*(\d+(?:\.\d+)?|\.\d+)(?:px)?\s*$/.exec(value ?? "");
  const size = found ? Number(found[1]) : 0;
  return size > 0 ? size : null;
}

/** The size of an SVG: what it says, else its view box, else a usual page. */
export function svgSize(root: Element): { width: number; height: number } {
  const box = (root.getAttribute("viewBox") ?? "").trim().split(/[\s,]+/).map(Number);
  const boxed = box.length === 4 && box.every(Number.isFinite) && box[2]! > 0 && box[3]! > 0;
  const ratio = boxed ? box[3]! / box[2]! : 2 / 3;
  const width = pixels(root.getAttribute("width"));
  const height = pixels(root.getAttribute("height"));
  if (width && height) return { width, height };
  if (width) return { width, height: width * ratio };
  if (height) return { width: height / ratio, height };
  return boxed ? { width: box[2]!, height: box[3]! } : { width: 1200, height: 800 };
}

/** The canvas for an SVG: twice its size, unless that is more than a browser draws. */
export function pngSize(size: { width: number; height: number }): { width: number; height: number } {
  const scale = Math.min(
    SCALE,
    MAX_SIDE / size.width,
    MAX_SIDE / size.height,
    Math.sqrt(MAX_PIXELS / (size.width * size.height)),
  );
  return {
    width: Math.max(1, Math.floor(size.width * scale)),
    height: Math.max(1, Math.floor(size.height * scale)),
  };
}

/**
 * Draw an SVG on white and return it as a PNG.
 *
 * :param source: the SVG text
 * :returns: the PNG
 */
export async function svgToPng(source: string): Promise<Blob> {
  const parsed = new DOMParser().parseFromString(namedSvg(source), "image/svg+xml");
  const root = parsed.documentElement;
  if (root.localName !== "svg") throw new Error("not an image");
  const size = pngSize(svgSize(root));
  if (!root.getAttribute("viewBox")) {
    const own = svgSize(root);
    root.setAttribute("viewBox", `0 0 ${own.width} ${own.height}`);
  }
  root.setAttribute("width", String(size.width));
  root.setAttribute("height", String(size.height));
  const image = new Image();
  image.src = svgImage(new XMLSerializer().serializeToString(parsed));
  await image.decode();
  const canvas = document.createElement("canvas");
  canvas.width = size.width;
  canvas.height = size.height;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("no canvas");
  context.fillStyle = "#ffffff";
  context.fillRect(0, 0, size.width, size.height);
  context.drawImage(image, 0, 0, size.width, size.height);
  const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, "image/png"));
  if (!blob) throw new Error("no image");
  return blob;
}

/**
 * Have the viewer draw a diagram out of sight and return its SVG text.
 *
 * :param viewOrigin: the viewer's address
 * :param source: the diagram's source
 * :returns: the drawn SVG
 */
export function diagramSvg(viewOrigin: string, source: string): Promise<string> {
  return new Promise((done, fail) => {
    const frame = document.createElement("iframe");
    frame.setAttribute("sandbox", "allow-scripts allow-forms");
    frame.setAttribute("aria-hidden", "true");
    frame.tabIndex = -1;
    // Out of sight but laid out: a diagram measures its own text.
    frame.style.cssText =
      "position:fixed;left:-10000px;top:0;width:1200px;height:800px;border:0;visibility:hidden";
    const timer = window.setTimeout(() => finish(() => fail(new Error("too slow"))), DIAGRAM_MS);

    function finish(settle: () => void) {
      window.clearTimeout(timer);
      window.removeEventListener("message", onMessage);
      frame.remove();
      settle();
    }

    function onMessage(event: MessageEvent) {
      if (event.source !== frame.contentWindow || event.origin !== "null") return;
      const data = event.data as Record<string, unknown> | null;
      if (typeof data !== "object" || data === null) return;
      if (data.type === "reef:ready") {
        frame.contentWindow?.postMessage(
          { type: "reef:show", kind: "mermaid", source, theme: "light", image: true },
          "*",
        );
      } else if (data.type === "reef:image" && typeof data.svg === "string") {
        const svg = data.svg;
        finish(() => done(svg));
      } else if (data.type === "reef:failed") {
        finish(() => fail(new Error("not drawn")));
      }
    }

    window.addEventListener("message", onMessage);
    frame.src = `${viewOrigin.replace(/\/+$/, "")}/frame`;
    document.body.append(frame);
  });
}
