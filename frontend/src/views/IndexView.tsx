/** Human-readable access to the same body-free index the assistant uses. */

import { ResourceLink } from "../components/ResourceLink";
import { TagLinks } from "../components/Tags";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { useIndex } from "../IndexProvider";

export default function IndexView() {
  const { rawIndex: index, error } = useIndex();
  const [openSpaces, setOpenSpaces] = useState<Set<string>>(() => new Set());

  // One space is asked for in the address, as on the Files page. It is then open.
  const only = useSearchParams()[0].get("space");
  const spaces = (index?.spaces ?? []).filter((space) => !only || space.alias === only);
  useEffect(() => {
    if (only) setOpenSpaces((shown) => new Set(shown).add(only));
  }, [only]);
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
          <h1>Engrams</h1>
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
          <Link to={only ? "/index" : "/"} className="index-back">
            {only ? "Show all spaces" : "View spaces"}
          </Link>
        </div>
      </div>

      {error && <div className="notice">{error}</div>}
      {!error && index === null && <p className="muted">Loading…</p>}
      {only && index && spaces.length === 0 && <div className="notice">You have no space called {only}.</div>}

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
                    to={`/s/${encodeURIComponent(space.alias)}`}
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
                        <ResourceLink
                          space={space.alias} path={engram.path}
                          className="index-page-title"
                        >
                          {engram.title || engram.path}
                        </ResourceLink>
                        <code>{engram.path}</code>
                      </div>
                      <div className="index-page-meta muted">
                        <TagLinks tags={engram.tags} />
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
                              <ResourceLink
                                key={`${reference.space}:${reference.path}`}
                                space={reference.space} path={reference.path}
                              >
                                {reference.space === space.alias
                                  ? reference.path
                                  : `${reference.space}:${reference.path}`}
                              </ResourceLink>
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
                      <ResourceLink
                        kind="files" space={space.alias} path={attachment.key}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {attachment.filename}
                      </ResourceLink>{" "}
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
