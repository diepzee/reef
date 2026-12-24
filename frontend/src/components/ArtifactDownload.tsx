/**
 * The Download menu of an artifact, for members and named recipients.
 *
 * Office files, PDF and the source come from the server, which checks access
 * again. A picture is made in this browser (see `artifactPng.ts`).
 */

import { useRef, useState } from "react";

import { ApiError, apiGetDownload, saveBlob } from "../api";
import { diagramSvg, svgToPng } from "../artifactPng";

const FORMATS: Record<string, ReadonlyArray<[format: string, label: string]>> = {
  markdown: [["docx", "Word"], ["pdf", "PDF"]],
  slides: [["pptx", "PowerPoint"], ["pdf", "PDF"]],
  sheet: [["xlsx", "Excel"], ["csv", "CSV, without formulas"]],
  svg: [["png", "Image (PNG)"]],
  mermaid: [["png", "Image (PNG)"]],
};

const REFUSALS: Record<string, string> = {
  export_busy: "Reef is making another file right now. Try again in a moment.",
  export_timeout: "This took too long to make. Download the source instead.",
  export_complex: "This is too large or complex for that format. Download the source instead.",
  export_formula:
    "This sheet has a formula that Reef does not put in a file. Download the source instead.",
  not_found: "This artifact is no longer available.",
};

/** What to tell the person when a file could not be made. */
function refusal(failure: unknown): string {
  return (
    (failure instanceof ApiError && REFUSALS[failure.code]) ||
    "Could not make that file. Try again, or download the source."
  );
}

export function ArtifactDownload({
  exportUrl,
  kind,
  source,
  version,
  viewOrigin,
}: {
  /** The address that makes a file in this format. */
  exportUrl: (format: string) => string;
  kind: string;
  source: string;
  version: number;
  viewOrigin: string | null;
}) {
  const menu = useRef<HTMLDetailsElement | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const formats = [...(FORMATS[kind] ?? []), ["source", "Source text"] as const].filter(
    // A diagram is drawn by the viewer, so without one there is no picture.
    ([format]) => !(format === "png" && kind === "mermaid" && viewOrigin === null),
  );

  async function download(format: string) {
    setBusy(true);
    setError(null);
    if (menu.current) menu.current.open = false;
    try {
      if (format === "png") {
        const svg = kind === "mermaid" ? await diagramSvg(viewOrigin ?? "", source) : source;
        saveBlob(await svgToPng(svg), `artifact-v${version}.png`);
      } else {
        await apiGetDownload(exportUrl(format), `artifact-v${version}.${format}`);
      }
    } catch (failure) {
      setError(refusal(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="artifact-download">
      <details ref={menu}>
        <summary>{busy ? "Making the file…" : "Download"}</summary>
        <div className="artifact-download-menu">
          {formats.map(([format, label]) => (
            <button key={format} type="button" disabled={busy} onClick={() => void download(format)}>
              {label}
            </button>
          ))}
        </div>
      </details>
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
