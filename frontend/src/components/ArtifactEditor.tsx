/**
 * Unified editor for every artifact kind, shared by `ArtifactView` (space
 * writers) and `SharedArtifactView` (`edit` shares).
 *
 * Uses one save and 409-conflict flow (`PUT` with `expected_version`,
 * preserving the person's text on conflict and showing every field that
 * differs). Documents and slides use the engram editor's auto-growing body
 * with a live draft preview; `html`, `svg`, `mermaid` and `react` edit source
 * with a live draft preview; `sheet` mounts a grid editor whose cells show
 * computed results at rest and raw formulas while edited.
 */

import { useEffect, useRef, useState, type FormEvent } from "react";

import { ApiError, apiGet, apiSend } from "../api";
import { isFrameKind } from "../artifactSvg";
import { APP_BASE } from "../markdown";
import { ArtifactPreview } from "./ArtifactPreview";
import { SheetEditor } from "./SheetEditor";

export interface SavedArtifactSnapshot {
  title: string;
  description: string;
  source: string;
  version: number;
}

export interface ArtifactEditorProps {
  kind: string;
  space?: string;
  viewOrigin: string | null;
  initialTitle: string;
  initialDescription: string;
  initialSource: string;
  initialVersion: number;
  saveUrl: string;
  reloadUrl: string;
  onSaved: (updated: SavedArtifactSnapshot) => void;
  onDirtyChange?: (dirty: boolean) => void;
}

interface Conflict {
  version: number;
  title: string;
  description: string;
  source: string;
}

export const UNSAVED_WARNING = "You have unsaved changes. Leave without saving?";

function autoGrow(el: HTMLTextAreaElement | null) {
  if (!el) return;
  el.style.height = "auto";
  el.style.height = `${Math.max(220, el.scrollHeight)}px`;
}

export function ArtifactEditor({
  kind,
  space = "",
  viewOrigin,
  initialTitle,
  initialDescription,
  initialSource,
  initialVersion,
  saveUrl,
  reloadUrl,
  onSaved,
  onDirtyChange,
}: ArtifactEditorProps) {
  const [title, setTitle] = useState(initialTitle);
  const [description, setDescription] = useState(initialDescription);
  const [source, setSource] = useState(initialSource);
  const [baseline, setBaseline] = useState({
    title: initialTitle,
    description: initialDescription,
    source: initialSource,
  });
  const [expectedVersion, setExpectedVersion] = useState(initialVersion);
  const [preview, setPreview] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState<Conflict | null>(null);

  const isSheet = kind === "sheet";
  const isProse = kind === "markdown" || kind === "slides";
  const canPreview = !isSheet && (!isFrameKind(kind) || viewOrigin !== null);
  const dirty =
    title !== baseline.title ||
    description !== baseline.description ||
    source !== baseline.source;

  const dirtyRef = useRef(dirty);
  dirtyRef.current = dirty;

  // Follow updates from outside (e.g. restoring an earlier version in History)
  // when the person has no unsaved draft.
  useEffect(() => {
    if (dirtyRef.current) return;
    setTitle(initialTitle);
    setDescription(initialDescription);
    setSource(initialSource);
    setBaseline({
      title: initialTitle,
      description: initialDescription,
      source: initialSource,
    });
    setExpectedVersion(initialVersion);
  }, [initialTitle, initialDescription, initialSource, initialVersion]);

  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  useEffect(() => {
    if (isProse && !preview) autoGrow(textareaRef.current);
  }, [source, preview, isProse]);

  useEffect(() => {
    onDirtyChange?.(dirty);
  }, [dirty, onDirtyChange]);

  useEffect(() => {
    return () => {
      onDirtyChange?.(false);
    };
  }, [onDirtyChange]);

  useEffect(() => {
    if (!dirty) return;
    function onBeforeUnload(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = "";
    }
    function onDocumentClick(event: MouseEvent) {
      if (
        event.defaultPrevented ||
        event.button !== 0 ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey
      ) {
        return;
      }
      const anchor = (event.target as Element | null)?.closest(
        "a[href]",
      ) as HTMLAnchorElement | null;
      if (!anchor) return;
      if (anchor.target && anchor.target !== "_self") return;
      const href = anchor.getAttribute("href") ?? "";
      if (!href || href.startsWith("#")) return;
      if (!window.confirm(UNSAVED_WARNING)) {
        event.preventDefault();
        event.stopPropagation();
      }
    }
    window.addEventListener("beforeunload", onBeforeUnload);
    document.addEventListener("click", onDocumentClick, true);
    return () => {
      window.removeEventListener("beforeunload", onBeforeUnload);
      document.removeEventListener("click", onDocumentClick, true);
    };
  }, [dirty]);

  async function handleSave(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    setSavedNotice(null);
    try {
      const updated = await apiSend<SavedArtifactSnapshot>("PUT", saveUrl, {
        expected_version: expectedVersion,
        title,
        description,
        source,
      });
      const nextTitle = updated?.title ?? title;
      const nextDesc = updated?.description ?? description;
      const nextSource = updated?.source ?? source;
      const nextVersion = updated?.version ?? expectedVersion + 1;
      setTitle(nextTitle);
      setDescription(nextDesc);
      setSource(nextSource);
      setExpectedVersion(nextVersion);
      setBaseline({ title: nextTitle, description: nextDesc, source: nextSource });
      setConflict(null);
      setSavedNotice(`Saved version ${nextVersion}.`);
      onSaved({
        title: nextTitle,
        description: nextDesc,
        source: nextSource,
        version: nextVersion,
      });
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 409) {
        if (failure.code === "private_content") {
          setError(
            failure.detail ||
              "This would copy text from your personal space into a shared artifact.",
          );
        } else {
          // Leave the person's text intact; fetch latest for comparison and advance
          // expectedVersion so clicking Save again applies cleanly.
          try {
            const latest = await apiGet<SavedArtifactSnapshot>(reloadUrl);
            setExpectedVersion(latest.version);
            setConflict({
              version: latest.version,
              title: latest.title,
              description: latest.description,
              source: latest.source,
            });
            onSaved({
              title: latest.title,
              description: latest.description,
              source: latest.source,
              version: latest.version,
            });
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
    setBaseline({
      title: conflict.title,
      description: conflict.description,
      source: conflict.source,
    });
    setExpectedVersion(conflict.version);
    setConflict(null);
    setError(null);
  }

  return (
    <form className="artifact-editor" onSubmit={handleSave}>
      {error && (
        <div className="notice" role="alert">
          {error}
        </div>
      )}
      {conflict && (
        <div className="notice ed-conflict shared-conflict" role="alert">
          <p>
            Someone saved version {conflict.version} while you were editing. Your text is still
            here. Save again to replace it with your text, or load the latest version.
          </p>
          {conflict.title !== title && <p>Latest title: {conflict.title}</p>}
          {conflict.description !== description && (
            <p>Latest description: {conflict.description}</p>
          )}
          {conflict.source !== source && (
            <details open>
              <summary>Latest saved source (v{conflict.version})</summary>
              <pre>
                <code>{conflict.source}</code>
              </pre>
            </details>
          )}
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

      <div className="ed-field">
        <label htmlFor="artifact-ed-title" className="ed-label">
          Title
        </label>
        <input
          id="artifact-ed-title"
          className="ed-input"
          type="text"
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          required
        />
      </div>

      <div className="ed-field">
        <label htmlFor="artifact-ed-desc" className="ed-label">
          Description
        </label>
        <input
          id="artifact-ed-desc"
          className="ed-input"
          type="text"
          value={description}
          onChange={(event) => setDescription(event.target.value)}
        />
      </div>

      <div className="ed-field">
        <div className="ed-label-row">
          <label htmlFor={isSheet ? undefined : "artifact-ed-source"} className="ed-label">
            {isSheet ? "Cells" : "Source"}
          </label>
          {canPreview && (
            <button
              type="button"
              className="ed-toggle"
              onClick={() => setPreview((value) => !value)}
            >
              {preview ? "Edit draft" : "Preview draft"}
            </button>
          )}
        </div>
        {isSheet ? (
          <SheetEditor source={source} onChange={setSource} />
        ) : preview && canPreview ? (
          <div className="artifact-editor-preview">
            <ArtifactPreview
              kind={kind}
              source={source}
              title={title}
              description={description}
              space={space}
              viewOrigin={viewOrigin}
              onWikiNavigate={
                space ? (to) => window.open(APP_BASE + to, "_blank", "noopener") : undefined
              }
            />
          </div>
        ) : (
          <textarea
            id="artifact-ed-source"
            ref={textareaRef}
            className={isProse ? "ed-input editor-textarea" : "shared-source-input"}
            rows={isProse ? 12 : 16}
            value={source}
            onChange={(event) => setSource(event.target.value)}
            spellCheck={isProse}
            required
          />
        )}
      </div>

      <div className="ed-toolbar">
        <button type="submit" className="ed-save" disabled={saving || (!isSheet && !source)}>
          {saving ? "Saving…" : conflict ? "Save my version" : "Save"}
        </button>
        <span className="ed-version-caption">
          v{expectedVersion} · saves as v{expectedVersion + 1}
        </span>
      </div>
    </form>
  );
}
