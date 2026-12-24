/**
 * A single artifact: a preview where that is safe, its source and its history.
 *
 * The source is somebody else's HTML, SVG, React or diagram, so it never
 * becomes part of this page as it is. An SVG is shown as an image, where
 * browsers run no script and load nothing from outside. Markdown takes the
 * sanitized route engrams take, and an image from another site becomes a link:
 * loading it would tell that site who opened the artifact, and when.
 * HTML, Mermaid and React run in a locked frame served from the viewer origin
 * when `view_origin` is configured; when it is null they stay source-only.
 */

import { useCallback, useEffect, useState, type MouseEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { ApiError, apiGet, apiSend } from "../api";
import { freezeKey } from "../artifactFreezeGuard";
import { ArtifactFrame, type FrameArtifactKind } from "../components/ArtifactFrame";
import { kindName } from "../components/ArtifactRows";
import { engramMetaSentence } from "../components/engramMeta";
import { renderMarkdown, wikiLinkClickTarget } from "../markdown";
import { relativeTime } from "../relativeTime";
import { encodeSpace, engramUrl, resourceApiUrl } from "../resourceUrls";
import type { Artifact, ArtifactVersion } from "../types";
import { useMe } from "../useMe";

/** What to say about a source that is no longer what it was. */
const STATE_NOTES = { unchanged: "", changed: " (changed since)", replaced: " (replaced)" };

const INLINE_PREVIEWED = ["svg", "markdown"];
const FRAME_PREVIEWED: readonly FrameArtifactKind[] = ["html", "mermaid", "react"];

const UNSHOWN_PLURALS: Record<string, string> = {
  html: "web pages",
  mermaid: "diagrams",
  react: "interactive pages",
};

type Tab = "preview" | "source" | "history";

function isFrameKind(kind: string): kind is FrameArtifactKind {
  return (FRAME_PREVIEWED as readonly string[]).includes(kind);
}

/** Where the root element starts, past an XML declaration, comments and doctype. */
const SVG_ROOT = /^((?:\s|<\?[^]*?\?>|<!--[^]*?-->|<![^-][^>]*>)*<svg)(?=[\s/>])/;

/**
 * An SVG as an image address. Standing alone it must name its namespace, which
 * assistants leave out because a web page does not need it.
 */
export function svgImage(source: string): string {
  const root = new DOMParser().parseFromString(source, "image/svg+xml").documentElement;
  const named =
    root.localName === "svg" && !root.namespaceURI
      ? source.replace(SVG_ROOT, '$1 xmlns="http://www.w3.org/2000/svg"')
      : source;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(named)}`;
}

function reasonOf(failure: unknown, fallback: string): string {
  return failure instanceof ApiError ? failure.detail || fallback : fallback;
}

export default function ArtifactView() {
  const { space = "", artifact: id = "" } = useParams<{ space: string; artifact: string }>();
  // A different artifact starts afresh: tab, history and a half-made deletion.
  return <ArtifactPage key={`${space}/${id}`} space={space} id={id} />;
}

function ArtifactPage({ space, id }: { space: string; id: string }) {
  const isPersonal = space === "personal";
  const { me } = useMe();
  const viewOrigin = me?.view_origin || null;
  const [artifact, setArtifact] = useState<Artifact | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab | null>(null);
  const [fullWindow, setFullWindow] = useState(false);

  const load = useCallback(
    () =>
      Promise.resolve()
        .then(() => apiGet<Artifact>(resourceApiUrl("artifacts", space, id)))
        .then((loaded) => {
          setArtifact(loaded);
          setError(null);
        })
        .catch((failure: unknown) =>
          setError(
            failure instanceof ApiError && failure.code === "not_found"
              ? "There is no artifact here. It may have been deleted, or it is in another space."
              : failure instanceof Error
                ? failure.message
                : "could not load the artifact",
          ),
        ),
    [space, id],
  );
  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!fullWindow) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setFullWindow(false);
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [fullWindow]);

  if (error && artifact === null) return <div className="notice">{error}</div>;
  if (artifact === null) return <p className="muted">Loading…</p>;

  const previewed =
    INLINE_PREVIEWED.includes(artifact.artifact_kind) ||
    (isFrameKind(artifact.artifact_kind) && viewOrigin !== null);
  const tabs: Tab[] = previewed ? ["preview", "source", "history"] : ["source", "history"];
  const shown = tab && tabs.includes(tab) ? tab : tabs[0]!;

  return (
    <div>
      <div className="page-bar">
        <Link to={`/s/${encodeSpace(space)}`} className="page-bar-crumb">
          ‹ <b>{isPersonal ? "Personal" : space}</b>
        </Link>
        <span className="page-bar-cover" />
        <CopyButton text={artifact.source} />
      </div>
      {error && <div className="notice">This page may be out of date: {error}</div>}
      <div className="reading">
        <h1 className="reading-title">{artifact.title}</h1>
        <p className="reading-meta">
          {kindName(artifact.artifact_kind)} ·{" "}
          {engramMetaSentence({
            space,
            personal: isPersonal,
            lastEditor: null,
            updated: artifact.updated_at,
            version: artifact.version,
          })}
        </p>
        <p>{artifact.description}</p>

        <div className="artifact-tabs-row">
          <div className="segview artifact-tabs" role="group" aria-label="Show">
            {tabs.map((name) => (
              <button
                key={name}
                type="button"
                className={`seg ${shown === name ? "seg-active" : ""}`}
                aria-pressed={shown === name}
                onClick={() => {
                  setTab(name);
                  if (name !== "preview") setFullWindow(false);
                }}
              >
                {name[0]!.toUpperCase() + name.slice(1)}
              </button>
            ))}
          </div>
          {shown === "preview" && (
            <button
              type="button"
              className="artifact-expand"
              onClick={() => setFullWindow(true)}
            >
              Full window
            </button>
          )}
        </div>

        {shown === "preview" && (
          <div
            className={fullWindow ? "artifact-fullscreen" : "artifact-stage"}
            role={fullWindow ? "dialog" : undefined}
            aria-modal={fullWindow ? true : undefined}
            aria-label={fullWindow ? artifact.title : undefined}
          >
            {fullWindow && (
              <div className="artifact-fullscreen-bar">
                <span className="artifact-fullscreen-title">{artifact.title}</span>
                <button type="button" onClick={() => setFullWindow(false)}>
                  Close
                </button>
              </div>
            )}
            <div className={fullWindow ? "artifact-fullscreen-body" : undefined}>
              <Preview
                key={artifact.version}
                artifact={artifact}
                space={space}
                id={id}
                viewOrigin={viewOrigin}
                fullWindow={fullWindow}
              />
            </div>
          </div>
        )}
        {shown === "source" && (
          <div className="page-body">
            {!previewed && (
              <p className="disclosure">
                Reef cannot show {UNSHOWN_PLURALS[artifact.artifact_kind] ?? "this kind"} yet.
                Ask your assistant to open this one, or copy the source.
              </p>
            )}
            <pre>
              <code>{artifact.source}</code>
            </pre>
          </div>
        )}
        {shown === "history" && (
          <History space={space} id={id} shown={artifact.version} reload={load} />
        )}

        <div className="page-body">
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
        </div>
      </div>
      <DeleteArtifact space={space} id={id} title={artifact.title} />
    </div>
  );
}

function CopyButton({ text }: { text: string }) {
  const [said, setSaid] = useState("Copy source");
  return (
    <button
      type="button"
      onClick={() =>
        Promise.resolve()
          .then(() => navigator.clipboard.writeText(text))
          .then(
            () => setSaid("Copied"),
            () => setSaid("Could not copy"),
          )
      }
    >
      {said}
    </button>
  );
}

function Preview({
  artifact,
  space,
  id,
  viewOrigin,
  fullWindow,
}: {
  artifact: Artifact;
  space: string;
  id: string;
  viewOrigin: string | null;
  fullWindow: boolean;
}) {
  const [broken, setBroken] = useState(false);
  const navigate = useNavigate();

  // As in an engram: a link inside the app does not reload it.
  function follow(event: MouseEvent<HTMLElement>) {
    const to = wikiLinkClickTarget(event);
    if (to === null) return;
    event.preventDefault();
    navigate(to);
  }

  if (artifact.artifact_kind === "markdown") {
    return (
      <div
        className="page-body artifact-document"
        onClick={follow}
        // Safe: renderMarkdown runs it through DOMPurify.
        dangerouslySetInnerHTML={{ __html: renderMarkdown(artifact.source, space, true) }}
      />
    );
  }
  if (isFrameKind(artifact.artifact_kind) && viewOrigin !== null) {
    return (
      <ArtifactFrame
        viewOrigin={viewOrigin}
        kind={artifact.artifact_kind}
        source={artifact.source}
        title={artifact.title}
        fullWindow={fullWindow}
        guardKey={freezeKey(space, id, artifact.version)}
      />
    );
  }
  if (broken) {
    return <p className="disclosure">This image cannot be shown. Its source may hold a mistake.</p>;
  }
  return (
    <div className="artifact-image">
      <img src={svgImage(artifact.source)} alt={artifact.description} onError={() => setBroken(true)} />
    </div>
  );
}

function History({ space, id, shown, reload }: {
  space: string;
  id: string;
  /** The version on the page, which a change elsewhere may have overtaken. */
  shown: number;
  reload: () => Promise<void>;
}) {
  const [versions, setVersions] = useState<ArtifactVersion[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const address = resourceApiUrl("artifacts", space, id);
  const current = versions?.[0]?.number;

  useEffect(() => {
    let cancelled = false;
    apiGet<{ versions: ArtifactVersion[] }>(`${address}/versions`).then(
      (found) => {
        if (!cancelled) setVersions(found.versions);
      },
      () => {
        if (!cancelled) setError("could not load the history");
      },
    );
    return () => {
      cancelled = true;
    };
  }, [address, shown]);

  useEffect(() => {
    if (current !== undefined && current > shown) void reload();
  }, [current, shown, reload]);

  async function restore(version: number) {
    setBusy(true);
    setError(null);
    try {
      await apiSend("POST", `${address}/restore`, { version });
      await reload();
    } catch (failure) {
      setError(reasonOf(failure, "could not go back to that version"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {error && <div className="notice">{error}</div>}
      {!error && versions === null && <p className="muted">Loading…</p>}
      {versions && (
        <ul className="page-rows">
          {versions.map((version) => (
            <li key={version.number} className="page-row artifact-version">
              <span className="page-row-text">
                <span className="page-row-title">
                  Version {version.number}
                  {version.number === current && " (current)"}
                </span>
                <span className="page-row-desc">{version.message}</span>
              </span>
              <span className="page-row-when">
                {relativeTime(version.created_at)}
                {version.author && ` · ${version.author}`}
              </span>
              {version.number !== current && (
                <button type="button" disabled={busy} onClick={() => restore(version.number)}>
                  Go back to {version.number}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

function DeleteArtifact({ space, id, title }: { space: string; id: string; title: string }) {
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();

  async function remove() {
    setDeleting(true);
    setError(null);
    try {
      await apiSend("DELETE", resourceApiUrl("artifacts", space, id));
      navigate("/artifacts");
    } catch (failure) {
      setDeleting(false);
      setError(reasonOf(failure, "could not delete that artifact"));
    }
  }

  return (
    <section className="page-danger">
      {error && <div className="notice">{error}</div>}
      {confirming ? (
        <>
          <p className="muted">
            This deletes <b>{title}</b> and its whole history, permanently. Links to it stop working.
          </p>
          <div className="ed-toolbar">
            <button type="button" className="danger" disabled={deleting} onClick={remove}>
              {deleting ? "Deleting…" : "Delete permanently"}
            </button>
            <button type="button" disabled={deleting} onClick={() => setConfirming(false)}>
              Cancel
            </button>
          </div>
        </>
      ) : (
        <button type="button" className="page-delete" onClick={() => setConfirming(true)}>
          Delete this artifact…
        </button>
      )}
    </section>
  );
}
