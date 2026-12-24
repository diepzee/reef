/**
 * An artifact shared with the signed-in person (`GET /api/shared/<share_id>`).
 *
 * Shows preview and source, plus a plain source editor when the share grants
 * `edit`. Sends `expected_version` on save and preserves the person's text on
 * a 409 conflict. Shows no history and no space name.
 */

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { ApiError, apiGet, apiSend } from "../api";
import { freezeKey } from "../artifactFreezeGuard";
import {
  INLINE_PREVIEWED,
  UNSHOWN_PLURALS,
  isFrameKind,
  kindName,
  type ReportReason,
} from "../artifactSvg";
import { ArtifactPreview } from "../components/ArtifactPreview";
import { SHARE_LEVEL_LABELS } from "../components/ArtifactShares";
import { ReportArtifact } from "../components/ReportArtifact";
import type { SharedArtifact } from "../types";
import { useMe } from "../useMe";

type Tab = "preview" | "source" | "edit";

const VISITOR_DISCLAIMER = "Made by somebody who uses Reef. Reef did not check it.";

interface Conflict {
  version: number;
  title: string;
  description: string;
  source: string;
}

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
  const [unsaved, setUnsaved] = useState(false);
  const [fullWindow, setFullWindow] = useState(false);
  const [copied, setCopied] = useState("Copy source");

  const address = `/api/shared/${encodeURIComponent(shareId)}`;

  const load = useCallback(
    () =>
      Promise.resolve()
        .then(() => apiGet<SharedArtifact>(address))
        .then((loaded) => {
          setArtifact(loaded);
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
    if (!unsaved) return;
    function onLeave(event: BeforeUnloadEvent) {
      event.preventDefault();
    }
    window.addEventListener("beforeunload", onLeave);
    return () => window.removeEventListener("beforeunload", onLeave);
  }, [unsaved]);

  useEffect(() => {
    if (!fullWindow) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setFullWindow(false);
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [fullWindow]);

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

  const previewed =
    INLINE_PREVIEWED.includes(artifact.kind) ||
    (isFrameKind(artifact.kind) && viewOrigin !== null);
  const tabs: Tab[] = [
    ...(previewed ? (["preview"] as const) : []),
    "source",
    ...(artifact.level === "edit" ? (["edit"] as const) : []),
  ];
  const shown = tab && tabs.includes(tab) ? tab : tabs[0]!;

  async function report(reason: ReportReason): Promise<void> {
    await apiSend("POST", `${address}/report`, { reason });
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

        {unsaved && shown !== "edit" && (
          <p className="disclosure">
            This is the saved version. Your changes are not saved yet; they are under Edit.
          </p>
        )}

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
              <ArtifactPreview
                key={artifact.version}
                kind={artifact.kind}
                source={artifact.source}
                title={artifact.title}
                description={artifact.description}
                viewOrigin={viewOrigin}
                fullWindow={fullWindow}
                guardKey={freezeKey("shared", shareId, artifact.version)}
              />
            </div>
          </div>
        )}

        {shown === "source" && (
          <div className="page-body">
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

        {/* Stays mounted on the other tabs, so that a draft is never lost. */}
        {artifact.level === "edit" && (
          <div hidden={shown !== "edit"}>
            <SharedSourceEditor
              address={address}
              artifact={artifact}
              onSaved={(saved) => setArtifact(saved)}
              onUnsaved={setUnsaved}
            />
          </div>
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

function SharedSourceEditor({
  address,
  artifact,
  onSaved,
  onUnsaved,
}: {
  address: string;
  artifact: SharedArtifact;
  onSaved: (saved: SharedArtifact) => void;
  onUnsaved: (unsaved: boolean) => void;
}) {
  const [title, setTitle] = useState(artifact.title);
  const [description, setDescription] = useState(artifact.description);
  const [source, setSource] = useState(artifact.source);
  const [expectedVersion, setExpectedVersion] = useState(artifact.version);
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState<Conflict | null>(null);

  const unsaved =
    title !== artifact.title ||
    description !== artifact.description ||
    source !== artifact.source;
  useEffect(() => {
    onUnsaved(unsaved);
  }, [unsaved, onUnsaved]);

  async function save(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    setSavedNotice(null);
    try {
      const updated = await apiSend<SharedArtifact>("PUT", address, {
        expected_version: expectedVersion,
        title,
        description,
        source,
      });
      setExpectedVersion(updated.version);
      setConflict(null);
      setSavedNotice(`Saved version ${updated.version}.`);
      onSaved(updated);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 409) {
        if (failure.code === "private_content") {
          setError(
            failure.detail ||
              "This would copy text from your personal space into a shared artifact.",
          );
        } else {
          // Leave the person's text completely untouched; fetch the latest version
          // for comparison and advance expectedVersion so the next Save applies.
          try {
            const latest = await apiGet<SharedArtifact>(address);
            setExpectedVersion(latest.version);
            setConflict({
              version: latest.version,
              title: latest.title,
              description: latest.description,
              source: latest.source,
            });
            onSaved(latest);
          } catch {
            setError(
              "Someone changed this artifact while you were editing it. Your text is still here, but the latest version could not be loaded.",
            );
          }
        }
      } else if (failure instanceof ApiError && failure.status === 404) {
        setError("You can no longer edit this artifact. Your text is still here.");
      } else {
        setError(
          failure instanceof ApiError && failure.detail
            ? failure.detail
            : "Could not save your changes. Your text is still here.",
        );
      }
    } finally {
      setSaving(false);
    }
  }

  function loadLatest() {
    if (!conflict) return;
    setTitle(conflict.title);
    setDescription(conflict.description);
    setSource(conflict.source);
    setExpectedVersion(conflict.version);
    setConflict(null);
    setError(null);
  }

  return (
    <form className="shared-editor" onSubmit={save}>
      {error && (
        <div className="notice" role="alert">
          {error}
        </div>
      )}
      {conflict && (
        <div className="notice shared-conflict" role="alert">
          <p>
            Someone saved version {conflict.version} while you were editing. Your text is still
            here. Save again to replace it with your text, or load the latest version.
          </p>
          {conflict.title !== title && <p>Latest title: {conflict.title}</p>}
          {conflict.description !== description && (
            <p>Latest description: {conflict.description}</p>
          )}
          <details open>
            <summary>Latest saved source (v{conflict.version})</summary>
            <pre>
              <code>{conflict.source}</code>
            </pre>
          </details>
          <div className="ed-toolbar">
            <button type="button" onClick={loadLatest}>
              Load latest
            </button>
          </div>
        </div>
      )}
      {savedNotice && (
        <p className="muted" role="status">
          {savedNotice}
        </p>
      )}

      <label className="share-label">
        <span>Title</span>
        <input
          type="text"
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          required
        />
      </label>

      <label className="share-label">
        <span>Description</span>
        <input
          type="text"
          value={description}
          onChange={(event) => setDescription(event.target.value)}
        />
      </label>

      <label className="share-label">
        <span>Source</span>
        <textarea
          className="shared-source-input"
          rows={16}
          value={source}
          onChange={(event) => setSource(event.target.value)}
          required
        />
      </label>

      <div className="ed-toolbar">
        <button type="submit" disabled={saving}>
          {saving ? "Saving…" : conflict ? "Save my version" : "Save"}
        </button>
      </div>
    </form>
  );
}
