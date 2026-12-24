/**
 * An artifact shared with the signed-in person (`GET /api/shared/<share_id>`).
 *
 * Shows preview and source, plus the unified artifact editor when the share
 * grants `edit`. Sends `expected_version` on save and preserves the person's
 * text on a 409 conflict. Shows no history and no space name.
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
  type ReportReason,
} from "../artifactSvg";
import { ArtifactComments } from "../components/ArtifactComments";
import { ArtifactDataBar, ArtifactDataQuestion } from "../components/ArtifactDataPanel";
import { ArtifactDownload } from "../components/ArtifactDownload";
import { ArtifactEditor } from "../components/ArtifactEditor";
import { ArtifactPreview } from "../components/ArtifactPreview";
import { SHARE_LEVEL_LABELS } from "../components/ArtifactShares";
import { ReportArtifact } from "../components/ReportArtifact";
import type { SharedArtifact } from "../types";
import { useMe } from "../useMe";
import { usePassageSelection } from "../usePassageSelection";
import { useUnsavedGuard } from "../useUnsavedGuard";

type Tab = "preview" | "source" | "edit";

const VISITOR_DISCLAIMER = "Made by somebody who uses Reef. Reef did not check it.";

export default function SharedArtifactView() {
  const { shareId = "" } = useParams<{ shareId: string }>();
  return <SharedArtifactPage key={shareId} shareId={shareId} />;
}

function SharedArtifactPage({ shareId }: { shareId: string }) {
  const { me } = useMe();
  const viewOrigin = me?.view_origin || null;
  const [artifact, setArtifact] = useState<SharedArtifact | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab | null>(null);
  const [editMounted, setEditMounted] = useState(false);
  const [unsavedEdit, setUnsavedEdit] = useState(false);
  const [unsavedComment, setUnsavedComment] = useState(false);
  const [pendingQuote, setPendingQuote] = useState<string | null>(null);
  const [focusComment, setFocusComment] = useState(0);
  const [fullWindow, setFullWindow] = useState(false);
  const [copied, setCopied] = useState("Copy source");
  const [withoutSaving, setWithoutSaving] = useState(false);
  const [versionConflict, setVersionConflict] = useState(false);
  const [showResetKey, setShowResetKey] = useState(0);
  const selectableRef = useRef<HTMLDivElement | null>(null);

  useUnsavedGuard(unsavedEdit || unsavedComment);

  const address = `/api/shared/${encodeURIComponent(shareId)}`;

  const load = useCallback(
    () =>
      Promise.resolve()
        .then(() => apiGet<SharedArtifact>(address))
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
            failure instanceof ApiError && failure.status === 404
              ? "This shared artifact is no longer available. The share may have been stopped, or it has ended."
              : "Reef could not open this right now. Check your connection and try again.",
          ),
        ),
    [address],
  );

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    setWithoutSaving(false);
    setVersionConflict(false);
  }, [artifact?.version]);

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

  const previewed =
    artifact !== null &&
    (INLINE_PREVIEWED.includes(artifact.kind) ||
      (isFrameKind(artifact.kind) && viewOrigin !== null));
  const mayComment =
    artifact !== null &&
    (artifact.level === "comment" ||
      artifact.level === "contribute" ||
      artifact.level === "edit");
  const tabs: Tab[] = [
    ...(previewed ? (["preview"] as const) : []),
    "source",
    ...(artifact?.level === "edit" ? (["edit"] as const) : []),
  ];
  const shown = tab && tabs.includes(tab) ? tab : tabs[0]!;
  const canSelectPassage =
    artifact !== null &&
    mayComment &&
    (shown === "source" ||
      (shown === "preview" && (artifact.kind === "markdown" || artifact.kind === "slides")));
  const { selectedQuote, selectionTooLong } = usePassageSelection(
    selectableRef,
    artifact?.source ?? "",
    canSelectPassage,
  );

  if (error && artifact === null) {
    return (
      <div>
        <div className="page-bar">
          <Link to="/artifacts" className="page-bar-crumb">
            ‹ <b>Artifacts</b>
          </Link>
        </div>
        <div className="notice">
          <p>{error}</p>
          <button type="button" onClick={() => void load()}>
            Try again
          </button>
        </div>
      </div>
    );
  }
  if (artifact === null) return <p className="muted">Loading…</p>;

  async function report(reason: ReportReason): Promise<void> {
    await apiSend("POST", `${address}/report`, { reason });
  }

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
        <Link to="/artifacts" className="page-bar-crumb">
          ‹ <b>Artifacts</b>
        </Link>
        <span className="page-bar-cover" />
        <button
          type="button"
          onClick={() =>
            Promise.resolve()
              .then(() => navigator.clipboard.writeText(artifact.source))
              .then(
                () => setCopied("Copied"),
                () => setCopied("Could not copy"),
              )
          }
        >
          {copied}
        </button>
      </div>

      <div className="reading">
        <p className="disclosure">{VISITOR_DISCLAIMER}</p>
        <h1 className="reading-title">{artifact.title}</h1>
        <p className="reading-meta">
          {kindName(artifact.kind)} · {SHARE_LEVEL_LABELS[artifact.level]} · v{artifact.version}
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
            exportUrl={(format) => `${address}/export?format=${format}`}
            kind={artifact.kind}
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
              artifact.kind === "markdown" || artifact.kind === "slides"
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
                  authorName={null}
                  isShared={true}
                  onAllow={allowData}
                  onWithoutSaving={() => setWithoutSaving(true)}
                />
              ) : (
                <ArtifactPreview
                  key={artifact.version}
                  kind={artifact.kind}
                  source={artifact.source}
                  title={artifact.title}
                  description={artifact.description}
                  viewOrigin={viewOrigin}
                  fullWindow={fullWindow}
                  guardKey={freezeKey("shared", shareId, artifact.version)}
                  keepsData={keepsData}
                  dataEnabled={keepsData}
                  storageBridge={storageBridge}
                  showResetKey={showResetKey}
                />
              )}
            </div>
          </div>
        )}

        {shown === "source" && (
          <div ref={selectableRef} className="page-body">
            {!previewed && (
              <p className="disclosure">
                Reef cannot show {UNSHOWN_PLURALS[artifact.kind] ?? "this kind"} yet. Copy the
                source to read or run it yourself.
              </p>
            )}
            <pre>
              <code>{artifact.source}</code>
            </pre>
          </div>
        )}

        {/* Mounts on first Edit click, then stays mounted across tabs so drafts survive. */}
        {artifact.level === "edit" && (editMounted || shown === "edit") && (
          <div hidden={shown !== "edit"}>
            <ArtifactEditor
              kind={artifact.kind}
              viewOrigin={viewOrigin}
              keepsData={keepsData}
              initialTitle={artifact.title}
              initialDescription={artifact.description}
              initialSource={artifact.source}
              initialVersion={artifact.version}
              saveUrl={address}
              reloadUrl={address}
              onSaved={(saved) =>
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
                )
              }
              onDirtyChange={setUnsavedEdit}
            />
          </div>
        )}

        {/* A view share sees no comments at all and makes no /comments request. */}
        {mayComment && (
          <ArtifactComments
            commentsUrl={`${address}/comments`}
            currentVersion={artifact.version}
            currentSource={artifact.source}
            mayComment={true}
            isShared={true}
            pendingQuote={pendingQuote}
            onClearPendingQuote={() => setPendingQuote(null)}
            focusRequest={focusComment}
            onDirtyChange={setUnsavedComment}
            onVersionConflict={() => {
              void load();
            }}
          />
        )}

        <div className="shared-report-section">
          <ReportArtifact onSubmit={report} />
        </div>
        <RemoveShare address={address} title={artifact.title} />
      </div>
    </div>
  );
}

function RemoveShare({ address, title }: { address: string; title: string }) {
  const [confirming, setConfirming] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();

  async function remove() {
    setRemoving(true);
    setError(null);
    try {
      await apiSend("DELETE", address);
      navigate("/artifacts");
    } catch {
      setRemoving(false);
      setError("Could not remove this. Try again.");
    }
  }

  return (
    <section className="page-danger">
      {error && <div className="notice">{error}</div>}
      {confirming ? (
        <>
          <p className="muted">
            You can no longer open <b>{title}</b> after this, unless somebody shares it with you
            again. The artifact itself stays.
          </p>
          <div className="ed-toolbar">
            <button type="button" className="danger" disabled={removing} onClick={remove}>
              {removing ? "Removing…" : "Remove"}
            </button>
            <button type="button" disabled={removing} onClick={() => setConfirming(false)}>
              Cancel
            </button>
          </div>
        </>
      ) : (
        <button type="button" className="page-delete" onClick={() => setConfirming(true)}>
          Remove from my list…
        </button>
      )}
    </section>
  );
}
