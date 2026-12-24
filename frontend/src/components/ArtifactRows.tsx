/** Artifacts as rows, on their own page and on the page of a space. */

import { Link } from "react-router-dom";

import { relativeTime } from "../relativeTime";
import { artifactUrl } from "../resourceUrls";
import type { ArtifactMeta } from "../types";

/** What a person calls each kind. */
const KINDS: Record<string, string> = {
  html: "Web page",
  react: "Interactive",
  svg: "Image",
  mermaid: "Diagram",
  markdown: "Document",
};

export function kindName(kind: string): string {
  return KINDS[kind] ?? kind;
}

export function ArtifactRows({ artifacts, showSpace = false }: {
  artifacts: ArtifactMeta[];
  showSpace?: boolean;
}) {
  return (
    <ul className="page-rows">
      {artifacts.map((artifact) => (
        <li key={artifact.artifact} className="page-row">
          <Link to={artifactUrl(artifact.space, artifact.artifact)} className="page-row-link">
            <span className="artifact-kind">{kindName(artifact.artifact_kind)}</span>
            <span className="page-row-text">
              <span className="page-row-title">{artifact.title}</span>
              <span className="page-row-desc">{artifact.description}</span>
            </span>
            <span className="page-row-when">
              {relativeTime(artifact.updated_at)}
              {showSpace && ` · ${artifact.space}`}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
