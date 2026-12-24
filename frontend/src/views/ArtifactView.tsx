/**
 * A single artifact: what it is, and its source as plain text.
 *
 * The source is somebody else's HTML, SVG or script. It is shown as text and
 * never rendered here: the viewer that runs it needs a domain of its own.
 */

import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ApiError, apiGet } from "../api";
import { engramMetaSentence } from "../components/engramMeta";
import { encodeSpace, engramUrl, resourceApiUrl } from "../resourceUrls";
import type { Artifact } from "../types";

/** What to say about a source that is no longer what it was. */
const STATE_NOTES = { unchanged: "", changed: " (changed since)", replaced: " (replaced)" };

export default function ArtifactView() {
  const { space = "", artifact: id = "" } = useParams<{ space: string; artifact: string }>();
  const isPersonal = space === "personal";
  const [artifact, setArtifact] = useState<Artifact | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setArtifact(null);
    setError(null);
    Promise.resolve()
      .then(() => apiGet<Artifact>(resourceApiUrl("artifacts", space, id)))
      .then((loaded) => {
        if (!cancelled) setArtifact(loaded);
      })
      .catch((failure: unknown) => {
        if (cancelled) return;
        setError(
          failure instanceof ApiError && failure.code === "not_found"
            ? "There is no artifact here. It may have been deleted, or it is in another space."
            : failure instanceof Error
              ? failure.message
              : "could not load the artifact",
        );
      });
    return () => {
      cancelled = true;
    };
  }, [space, id]);

  if (error) return <div className="notice">{error}</div>;
  if (artifact === null) return <p className="muted">Loading…</p>;

  return (
    <div>
      <div className="page-bar">
        <Link to={`/s/${encodeSpace(space)}`} className="page-bar-crumb">
          ‹ <b>{isPersonal ? "Personal" : space}</b>
        </Link>
      </div>
      <div className="reading">
        <h1 className="reading-title">{artifact.title}</h1>
        <p className="reading-meta">
          {engramMetaSentence({
            space,
            personal: isPersonal,
            lastEditor: null,
            updated: artifact.updated_at,
            version: artifact.version,
          })}
        </p>
        <div className="page-body">
          <p>{artifact.description}</p>
          {artifact.linked_from && (
            <>
              <h2>Linked from</h2>
              <ul>
                {artifact.linked_from.map((engram) => (
                  <li key={engram.path}>
                    <Link to={engramUrl(space, engram.path)}>{engram.title || engram.path}</Link>
                  </li>
                ))}
              </ul>
            </>
          )}
          {artifact.based_on && (
            <>
              <h2>Based on</h2>
              <ul>
                {artifact.based_on.map((source, place) =>
                  source.state === "deleted" ? (
                    <li key={place}>A deleted engram</li>
                  ) : (
                    <li key={place}>
                      <Link to={engramUrl(space, source.path)}>{source.title || source.path}</Link>
                      {STATE_NOTES[source.state]}
                    </li>
                  ),
                )}
              </ul>
            </>
          )}
          <h2>Source ({artifact.artifact_kind})</h2>
          <pre>
            <code>{artifact.source}</code>
          </pre>
        </div>
      </div>
    </div>
  );
}
