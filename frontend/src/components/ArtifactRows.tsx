/** Artifacts as rows, on their own page and on the page of a space. */

import { Link } from "react-router-dom";

import { kindName } from "../artifactSvg";
import { relativeTime } from "../relativeTime";
import { artifactUrl } from "../resourceUrls";
import type { ArtifactMeta } from "../types";
import { TagLinks } from "./Tags";

export { kindName };

export function ArtifactRows({ artifacts, showSpace = false, folderMark, pick }: {
  artifacts: ArtifactMeta[];
  showSpace?: boolean;
  /** What to call an artifact's folder here; null to say nothing. */
  folderMark?: (artifact: ArtifactMeta) => string | null;
  /** Lets the person select rows and drag them to a folder; `may` says which. */
  pick?: {
    selected: Set<string>;
    may: (artifact: ArtifactMeta) => boolean;
    toggle: (id: string) => void;
  };
}) {
  return (
    <ul className="page-rows">
      {artifacts.map((artifact) => (
        <li
          key={artifact.artifact}
          className={`page-row ${pick ? "page-row-pick" : ""}`}
          draggable={pick?.may(artifact)}
          onDragStart={(event) => {
            if (!pick?.may(artifact)) return;
            const { selected } = pick;
            const ids = selected.has(artifact.artifact) ? [...selected] : [artifact.artifact];
            event.dataTransfer.setData("application/reef-artifacts", JSON.stringify(ids));
          }}
        >
          {pick?.may(artifact) && (
            <input
              type="checkbox"
              className="files-pick"
              aria-label={`Select ${artifact.title}`}
              checked={pick.selected.has(artifact.artifact)}
              onChange={() => pick.toggle(artifact.artifact)}
            />
          )}
          <Link to={artifactUrl(artifact.space, artifact.artifact)} className="page-row-link">
            <span className="artifact-kind">{kindName(artifact.artifact_kind)}</span>
            <span className="page-row-text">
              <span className="page-row-title">{artifact.title}</span>
              <span className="page-row-desc">{artifact.description}</span>
            </span>
            <span className="page-row-when">
              {folderMark?.(artifact) && (
                <>
                  <span className="artifact-folder-mark" title={artifact.folder?.path}>
                    {folderMark(artifact)}
                  </span>
                  {" · "}
                </>
              )}
              {showSpace && `${artifact.space} · `}
              {relativeTime(artifact.updated_at)}
            </span>
          </Link>
          <TagLinks tags={artifact.tags} most={4} />
        </li>
      ))}
    </ul>
  );
}
