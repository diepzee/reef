/** Human-readable access to the same body-free index the assistant uses. */

import { useState } from "react";
import { Link } from "react-router-dom";

import { useIndex } from "../IndexProvider";

export default function IndexView() {
  const { rawIndex: index, error } = useIndex();
  const [openSpaces, setOpenSpaces] = useState<Set<string>>(() => new Set());

  const spaces = index?.spaces ?? [];
  const engramCount = spaces.reduce((total, space) => total + space.engrams.length, 0);
  const allOpen = spaces.length > 0 && spaces.every((space) => openSpaces.has(space.alias));

  function toggleSpace(alias: string, nextOpen: boolean) {
    setOpenSpaces((prev) => {
      const next = new Set(prev);
      if (nextOpen) next.add(alias);
      else next.delete(alias);
      return next;
    });
  }

  function toggleAll() {
    if (allOpen) {
      setOpenSpaces(new Set());
    } else {
      setOpenSpaces(new Set(spaces.map((space) => space.alias)));
    }
  }

  return (
    <div>
      <div className="index-head">
        <div>
          <h1>Index</h1>
          {index && (
            <p className="muted">
              {spaces.length} {spaces.length === 1 ? "space" : "spaces"} ·{" "}
              {engramCount} {engramCount === 1 ? "engram" : "engrams"} · engram bodies omitted
            </p>
          )}
        </div>
        <div className="index-head-actions">
          {spaces.length > 0 && (
            <button type="button" onClick={toggleAll}>
              {allOpen ? "Collapse all" : "Expand all"}
            </button>
          )}
          <Link to="/" className="index-back">
            View spaces
          </Link>
        </div>
      </div>

      {error && <div className="notice">{error}</div>}
      {!error && index === null && <p className="muted">Loading…</p>}

      {spaces.map((space) => {
        const isOpen = openSpaces.has(space.alias);
        return (
          <details
            key={space.alias}
            className="index-space"
            open={isOpen}
            onToggle={(event) => {
              const nowOpen = event.currentTarget.open;
              if (nowOpen !== isOpen) toggleSpace(space.alias, nowOpen);
            }}
          >
            <summary className="index-space-head">
              <span className="index-space-title">
                <svg
                  className="index-space-chevron"
                  width="12"
                  height="12"
                  viewBox="0 0 12 12"
                  aria-hidden="true"
                >
                  <path d="M4.5 2.5 8 6l-3.5 3.5" />
                </svg>
                <h2>
                  <Link
                    to={`/s/${space.alias}`}
                    onClick={(event) => event.stopPropagation()}
                  >
                    {space.alias}
                  </Link>
                </h2>
              </span>
              <span className="index-space-meta muted">
                v{space.version} · {space.engrams.length}{" "}
                {space.engrams.length === 1 ? "engram" : "engrams"}
                {space.attachments.length > 0 &&
                  ` · ${space.attachments.length} ${
                    space.attachments.length === 1 ? "file" : "files"
                  }`}
              </span>
            </summary>

            {space.engrams.length === 0 ? (
              <p className="muted index-empty">No engrams.</p>
            ) : (
              <ul className="index-pages">
                {space.engrams.map((engram) => (
                  <li key={engram.path} className="index-page">
                    <div className="index-page-row">
                      <div className="index-page-titleline">
                        <Link
                          to={`/s/${space.alias}/engram/${engram.path}`}
                          className="index-page-title"
                        >
                          {engram.title || engram.path}
                        </Link>
                        <code>{engram.path}</code>
                      </div>
                      <div className="index-page-meta muted">
                        {engram.tags.map((tag) => (
                          <span key={tag} className="index-tag">
                            {tag}
                          </span>
                        ))}
                        <span>v{engram.version}</span>
                        <span>{engram.size.toLocaleString()} chars</span>
                      </div>
                    </div>

                    {(engram.description || engram.references.length > 0) && (
                      <div className="index-page-sub">
                        {engram.description && (
                          <p className="index-page-desc">{engram.description}</p>
                        )}
                        {engram.references.length > 0 && (
                          <div className="index-references">
                            <span className="muted">Links:</span>
                            {engram.references.map((reference) => (
                              <Link
                                key={`${reference.space}:${reference.path}`}
                                to={`/s/${reference.space}/engram/${reference.path}`}
                              >
                                {reference.space === space.alias
                                  ? reference.path
                                  : `${reference.space}:${reference.path}`}
                              </Link>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}

            {space.attachments.length > 0 && (
              <details className="index-attachments">
                <summary>
                  {space.attachments.length}{" "}
                  {space.attachments.length === 1 ? "file" : "files"}
                </summary>
                <ul>
                  {space.attachments.map((attachment) => (
                    <li key={attachment.key}>
                      <a
                        href={`/api/files/${encodeURIComponent(space.alias)}/${attachment.key
                          .split("/")
                          .map(encodeURIComponent)
                          .join("/")}`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {attachment.filename}
                      </a>{" "}
                      <span className="muted">
                        {attachment.mime} · {attachment.size.toLocaleString()} bytes
                      </span>
                      {attachment.description && <div>{attachment.description}</div>}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </details>
        );
      })}

      {index && (
        <details className="raw-index">
          <summary>Raw index JSON</summary>
          <pre>{JSON.stringify(index, null, 2)}</pre>
        </details>
      )}
    </div>
  );
}
