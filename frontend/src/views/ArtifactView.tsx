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

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { ApiError, apiGet, apiSend } from "../api";
import { freezeKey } from "../artifactFreezeGuard";
import {
  createApiStorageBridge,
  createRejectedStorageBridge,
} from "../artifactStorage";
import {
  INLINE_PREVIEWED,
  UNSHOWN_PLURALS,
  isFrameKind,
  kindName,
  svgImage,
} from "../artifactSvg";
import { ArtifactComments } from "../components/ArtifactComments";
import { ArtifactDataBar, ArtifactDataQuestion } from "../components/ArtifactDataPanel";
import { ArtifactDownload } from "../components/ArtifactDownload";
import { ArtifactEditor, UNSAVED_WARNING } from "../components/ArtifactEditor";
import { ArtifactPreview } from "../components/ArtifactPreview";
import { ArtifactShares, useArtifactShares } from "../components/ArtifactShares";
import { engramMetaSentence } from "../components/engramMeta";
import { relativeTime } from "../relativeTime";
import { encodeSpace, engramUrl, resourceApiUrl } from "../resourceUrls";
import type { Artifact, ArtifactVersion } from "../types";
import { useMe } from "../useMe";
import { usePassageSelection } from "../usePassageSelection";
import { useUnsavedGuard } from "../useUnsavedGuard";

export { svgImage };

/** What to say about a source that is no longer what it was. */
const STATE_NOTES = { unchanged: "", changed: " (changed since)", replaced: " (replaced)" };

type Tab = "preview" | "source" | "edit" | "history";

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
  const navigate = useNavigate();
  const viewOrigin = me?.view_origin || null;
  const [artifact, setArtifact] = useState<Artifact | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab | null>(null);
  const [editMounted, setEditMounted] = useState(false);
  const [unsavedEdit, setUnsavedEdit] = useState(false);
  const [unsavedComment, setUnsavedComment] = useState(false);
  const [pendingQuote, setPendingQuote] = useState<string | null>(null);
  const [focusComment, setFocusComment] = useState(0);
  const [fullWindow, setFullWindow] = useState(false);
  const [shareOpen, setShareOpen] = useState(false);
  const [withoutSaving, setWithoutSaving] = useState(false);
  const [versionConflict, setVersionConflict] = useState(false);
  const [showResetKey, setShowResetKey] = useState(0);
  const shares = useArtifactShares(space, id);
  const selectableRef = useRef<HTMLDivElement | null>(null);

  const anyUnsaved = unsavedEdit || unsavedComment;
  useUnsavedGuard(anyUnsaved);

  const load = useCallback(
    () =>
      Promise.resolve()
        .then(() => apiGet<Artifact>(resourceApiUrl("artifacts", space, id)))
        .then((loaded) => {
          setArtifact(loaded);
          setVersionConflict(false);
          if (loaded.data?.consent !== "ask") {
            setWithoutSaving(false);
          }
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
    setWithoutSaving(false);
    setVersionConflict(false);
  }, [artifact?.version]);

  const address = resourceApiUrl("artifacts", space, id);
  const keepsData = artifact?.data != null;
  const dataConsent = artifact?.data?.consent ?? null;
  const dataAllowed = keepsData && (dataConsent === "own" || dataConsent === "allowed");
  const needsConsent = keepsData && dataConsent === "ask" && !withoutSaving;
  const artifactVersion = artifact?.version ?? 0;

  const storageBridge = useMemo(() => {
    if (!keepsData) return undefined;
    if (dataAllowed) {
      return createApiStorageBridge({
        dataUrl: `${address}/data`,
        version: artifactVersion,
        onVersionConflict: () => setVersionConflict(true),
      });
    }
    return createRejectedStorageBridge(
      "Nothing is saved. You chose to show this artifact without saving.",
    );
  }, [keepsData, dataAllowed, address, artifactVersion]);

  useEffect(() => {
    if (!fullWindow) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setFullWindow(false);
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [fullWindow]);

  const mayWrite = Boolean(shares.data?.may_write ?? shares.data?.may_share);
  const previewed =
    artifact !== null &&
    (INLINE_PREVIEWED.includes(artifact.artifact_kind) ||
      (isFrameKind(artifact.artifact_kind) && viewOrigin !== null));
  const tabs: Tab[] = [
    ...(previewed ? (["preview"] as const) : []),
    "source",
    ...(mayWrite ? (["edit"] as const) : []),
    "history",
  ];
  const shown = tab && tabs.includes(tab) ? tab : tabs[0]!;
  const canSelectPassage =
    artifact !== null &&
    mayWrite &&
    (shown === "source" ||
      (shown === "preview" &&
        (artifact.artifact_kind === "markdown" || artifact.artifact_kind === "slides")));
  const { selectedQuote, selectionTooLong } = usePassageSelection(
    selectableRef,
    artifact?.source ?? "",
    canSelectPassage,
  );

  if (error && artifact === null) return <div className="notice">{error}</div>;
  if (artifact === null) return <p className="muted">Loading…</p>;

  async function allowData() {
    if (!artifact) return;
    await apiSend("PUT", `${address}/data/consent`, { version: artifact.version });
    const wasWithoutSaving = withoutSaving;
    setWithoutSaving(false);
    setVersionConflict(false);
    setArtifact((prev) =>
      prev && prev.data ? { ...prev, data: { ...prev.data, consent: "allowed" } } : prev,
    );
    if (wasWithoutSaving) setShowResetKey((n) => n + 1);
  }

  async function stopAllowing() {
    await apiSend("DELETE", `${address}/data/consent`);
    setWithoutSaving(false);
    setFullWindow(false);
    setArtifact((prev) =>
      prev && prev.data ? { ...prev, data: { ...prev.data, consent: "ask" } } : prev,
    );
  }

  async function eraseData(shared: boolean) {
    await apiSend("DELETE", `${address}/data?shared=${shared ? "true" : "false"}`);
    setShowResetKey((n) => n + 1);
  }

  return (
    <div>
      <div className="page-bar">
        <Link to={`/s/${encodeSpace(space)}`} className="page-bar-crumb">
          ‹ <b>{isPersonal ? "Personal" : space}</b>
        </Link>
        <span className="page-bar-cover" />
        {shares.data?.may_share && !shares.data.blocked && (
          <button type="button" onClick={() => setShareOpen((was) => !was)}>
            Share
          </button>
        )}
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
                  if (name === "edit") setEditMounted(true);
                  if (name !== "preview") setFullWindow(false);
                }}
              >
                {name[0]!.toUpperCase() + name.slice(1)}
              </button>
            ))}
          </div>
          <ArtifactDownload
            exportUrl={(format) =>
              `${address}/export?format=${format}&version=${artifact.version}`
            }
            kind={artifact.artifact_kind}
            source={artifact.source}
            version={artifact.version}
            viewOrigin={viewOrigin}
          />
          {shown === "preview" && !needsConsent && (
            <button
              type="button"
              className="artifact-expand"
              onClick={() => setFullWindow(true)}
            >
              Full window
            </button>
          )}
        </div>

        {artifact.data && (
          <ArtifactDataBar
            data={artifact.data}
            withoutSaving={withoutSaving}
            versionConflict={versionConflict}
            onAllow={allowData}
            onStopAllowing={stopAllowing}
            onEraseMine={() => eraseData(false)}
            onEraseShared={() => eraseData(true)}
            onReload={() => void load()}
          />
        )}

        {unsavedEdit && shown !== "edit" && (
          <p className="disclosure">
            This is the saved version. Your changes are not saved yet; they are under Edit.
          </p>
        )}

        {selectedQuote && (
          <div className="comment-selection-bar" role="region" aria-label="Selected passage">
            <span className="comment-selection-snippet">
              “{selectedQuote.length > 90 ? `${selectedQuote.slice(0, 90)}…` : selectedQuote}”
            </span>
            <button
              type="button"
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => {
                setPendingQuote(selectedQuote);
                setFocusComment((n) => n + 1);
                window.getSelection()?.removeAllRanges();
              }}
            >
              Comment on selected text
            </button>
          </div>
        )}
        {selectionTooLong && (
          <p className="muted">Select up to 2,000 characters to quote a passage.</p>
        )}

        {shown === "preview" && (
          <div
            ref={
              artifact.artifact_kind === "markdown" || artifact.artifact_kind === "slides"
                ? selectableRef
                : undefined
            }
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
              {needsConsent ? (
                <ArtifactDataQuestion
                  authorName={artifact.data?.author_name ?? null}
                  isShared={false}
                  onAllow={allowData}
                  onWithoutSaving={() => setWithoutSaving(true)}
                />
              ) : (
                <ArtifactPreview
                  key={artifact.version}
                  kind={artifact.artifact_kind}
                  source={artifact.source}
                  title={artifact.title}
                  description={artifact.description}
                  space={space}
                  viewOrigin={viewOrigin}
                  fullWindow={fullWindow}
                  guardKey={freezeKey(space, id, artifact.version)}
                  keepsData={keepsData}
                  dataEnabled={keepsData}
                  storageBridge={storageBridge}
                  showResetKey={showResetKey}
                  onWikiNavigate={(to) => {
                    if (anyUnsaved && !window.confirm(UNSAVED_WARNING)) return;
                    navigate(to);
                  }}
                />
              )}
            </div>
          </div>
        )}
        {shown === "source" && (
          <div ref={selectableRef} className="page-body">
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
        {/* Mounts on first Edit click, then stays mounted across tabs so drafts survive. */}
        {mayWrite && (editMounted || shown === "edit") && (
          <div hidden={shown !== "edit"}>
            <ArtifactEditor
              kind={artifact.artifact_kind}
              space={space}
              viewOrigin={viewOrigin}
              keepsData={keepsData}
              initialTitle={artifact.title}
              initialDescription={artifact.description}
              initialSource={artifact.source}
              initialVersion={artifact.version}
              saveUrl={address}
              reloadUrl={address}
              onSaved={(saved) => {
                setArtifact((prev) =>
                  prev
                    ? {
                        ...prev,
                        title: saved.title,
                        description: saved.description,
                        source: saved.source,
                        version: saved.version,
                      }
                    : prev,
                );
                void load();
                void shares.reload();
              }}
              onDirtyChange={setUnsavedEdit}
            />
          </div>
        )}
        {shown === "history" && (
          <History space={space} id={id} shown={artifact.version} keepsData={keepsData} reload={load} />
        )}

        <ArtifactComments
          commentsUrl={`${address}/comments`}
          currentVersion={artifact.version}
          currentSource={artifact.source}
          mayComment={mayWrite}
          pendingQuote={pendingQuote}
          onClearPendingQuote={() => setPendingQuote(null)}
          focusRequest={focusComment}
          onDirtyChange={setUnsavedComment}
          onVersionConflict={() => {
            void load();
            void shares.reload();
          }}
        />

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
        <ArtifactShares
          space={space}
          id={id}
          currentVersion={artifact.version}
          keepsData={keepsData}
          data={shares.data}
          loadError={shares.error}
          reload={shares.reload}
          formOpen={shareOpen}
          onCloseForm={() => setShareOpen(false)}
        />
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

function History({ space, id, shown, keepsData, reload }: {
  space: string;
  id: string;
  /** The version on the page, which a change elsewhere may have overtaken. */
  shown: number;
  keepsData: boolean;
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
      {keepsData && (
        <p className="disclosure">
          Only the current version uses saved data. Earlier versions run without it.
        </p>
      )}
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
