/**
 * The engram editor: loads an existing engram, then hands off to {@link EngramEditor}.
 *
 * `EngramEditor` itself is exported for reuse: `NewEngram` renders it directly
 * in create mode, once a valid path has been chosen, so there is exactly
 * one editing UI and one save/conflict code path for both create and edit.
 */

import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { ApiError, apiGet, apiSend } from "../api";
import { engramAddress, engramUrl, resourceApiUrl } from "../resourceUrls";
import { useTagOffers } from "../components/Tags";
import { useIndex } from "../IndexProvider";
import { APP_BASE, renderMarkdown, wikiLinkClickTarget } from "../markdown";
import { indexDescription } from "../summary";
import type { Engram } from "../types";

export default function Editor() {
  const { space, path, error: addressError } = engramAddress(useLocation().pathname);

  const [engram, setEngram] = useState<Engram | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setEngram(null);
    setError(null);
    Promise.resolve().then(() => {
      if (addressError) throw new Error(addressError);
      return apiGet<Engram>(resourceApiUrl("engrams", space, path));
    })
      .then((loaded) => {
        if (!cancelled) setEngram(loaded);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "could not load the engram");
      });
    return () => {
      cancelled = true;
    };
  }, [space, path, addressError]);

  if (addressError || error) {
    return <div className="notice">{addressError || error}</div>;
  }
  if (engram === null) {
    return <p className="muted">Loading…</p>;
  }

  return (
    <EngramEditor
      space={space}
      path={path}
      mode="edit"
      initialTitle={engram.title}
      initialTags={engram.tags}
      initialBody={engram.body}
      initialVersion={engram.version}
    />
  );
}

/** Grow a textarea to fit its content, so the body field never scrolls internally. */
function autoGrow(el: HTMLTextAreaElement | null) {
  if (!el) return;
  el.style.height = "auto";
  el.style.height = `${el.scrollHeight}px`;
}

/** Props for {@link EngramEditor}. */
interface EngramEditorProps {
  space: string;
  path: string;
  mode: "edit" | "create";
  initialTitle: string;
  initialTags: string[];
  initialBody: string;
  /** The engram's current version in edit mode; `0` requires creation. */
  initialVersion: number | null;
}

/** What the server holds once a save has raced ahead of this draft. */
interface Conflict {
  version: number;
  body: string;
}

/**
 * The editing form shared by "edit an existing engram" and "create a new engram".
 *
 * In edit mode, on a 409 (`version_conflict`) the draft is left exactly as the author
 * left it — no silent merge, no discarded typing — while the latest saved
 * body is fetched and shown read-only for comparison. `expectedVersion` is
 * advanced to the latest version so the next Save applies cleanly once the
 * author has manually reconciled the two.
 */
export function EngramEditor({
  space,
  path,
  mode,
  initialTitle,
  initialTags,
  initialBody,
  initialVersion,
}: EngramEditorProps) {
  const navigate = useNavigate();
  const { refresh } = useIndex();

  const [title, setTitle] = useState(initialTitle);
  const [tags, setTags] = useState<string[]>(() =>
    Array.from(
      new Set(initialTags.map((t) => t.trim()).filter((t) => t.length > 0)),
    ),
  );
  const [tagDraft, setTagDraft] = useState("");
  const offers = useTagOffers([space], tags);
  const [body, setBody] = useState(initialBody);
  const [message, setMessage] = useState("");
  const [preview, setPreview] = useState(false);
  const [expectedVersion, setExpectedVersion] = useState<number | null>(initialVersion);

  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [conflict, setConflict] = useState<Conflict | null>(null);

  const tagInputRef = useRef<HTMLInputElement | null>(null);
  const bodyRef = useRef<HTMLTextAreaElement | null>(null);
  useEffect(() => {
    autoGrow(bodyRef.current);
  }, [body, preview]);

  function mergeTagList(existing: string[], raw: string): string[] {
    const next = [...existing];
    for (const part of raw.split(",")) {
      const cleaned = part.trim();
      if (cleaned.length > 0 && !next.includes(cleaned)) {
        next.push(cleaned);
      }
    }
    return next;
  }

  function commitTagDraft(raw: string) {
    if (!raw.trim()) {
      setTagDraft("");
      return;
    }
    setTags((prev) => mergeTagList(prev, raw));
    setTagDraft("");
  }

  function handleTagInputChange(value: string) {
    if (value.includes(",")) {
      const parts = value.split(",");
      const remainder = parts.pop() ?? "";
      setTags((prev) => mergeTagList(prev, parts.join(",")));
      setTagDraft(remainder);
    } else {
      setTagDraft(value);
    }
  }

  function handleTagKeyDown(event: React.KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter" || event.key === ",") {
      event.preventDefault();
      commitTagDraft(tagDraft);
    } else if (event.key === "Backspace" && tagDraft === "" && tags.length > 0) {
      setTags((prev) => prev.slice(0, -1));
    }
  }

  function removeTag(tagToRemove: string) {
    setTags((prev) => prev.filter((t) => t !== tagToRemove));
  }

  async function handleSave(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setSaveError(null);
    try {
      const finalTags = mergeTagList(tags, tagDraft);
      setTags(finalTags);
      setTagDraft("");
      await apiSend<Engram>("PUT", resourceApiUrl("engrams", space, path), {
        body,
        title,
        tags: finalTags,
        message,
        expected_version: expectedVersion,
      });
      await refresh();
      navigate(engramUrl(space, path));
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        if (mode === "create") {
          setSaveError("an engram with this name already exists");
          return;
        }
        try {
          const latest = await apiGet<Engram>(resourceApiUrl("engrams", space, path));
          setConflict({ version: latest.version, body: latest.body });
          setExpectedVersion(latest.version);
        } catch (fetchErr: unknown) {
          setSaveError(
            fetchErr instanceof ApiError
              ? fetchErr.message
              : "someone else saved this engram, and the latest version could not be fetched",
          );
        }
      } else if (err instanceof ApiError) {
        setSaveError(err.detail ?? err.message);
      } else {
        setSaveError(err instanceof Error ? err.message : "could not save the engram");
      }
    } finally {
      setSaving(false);
    }
  }

  return (
    <div>
      <div className="ed-head">
        <h1>{mode === "create" ? "New engram" : `Edit ${path}`}</h1>
        <span className="ed-head-path">{space}/{path}</span>
      </div>

      {saveError && <div className="notice">{saveError}</div>}
      {conflict && (
        <div className="ed-conflict">
          Someone saved this engram while you were editing (now v{conflict.version}).
          Your text is kept below; the latest version is shown for comparison.
        </div>
      )}

      <form onSubmit={handleSave}>
        <div className="ed-field">
          <label htmlFor="editor-title" className="ed-label">
            Title
          </label>
          <input
            id="editor-title"
            className="ed-input"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            autoComplete="off"
          />
        </div>

        <div className="ed-field">
          <label htmlFor="editor-tags" className="ed-label">
            Tags
          </label>
          <div
            className="ed-tag-box"
            onClick={() => tagInputRef.current?.focus()}
          >
            {tags.map((tag) => (
              <span key={tag} className="ed-tag-chip">
                <span>{tag}</span>
                <button
                  type="button"
                  className="ed-tag-remove"
                  aria-label={`Remove tag ${tag}`}
                  onClick={(event) => {
                    event.stopPropagation();
                    removeTag(tag);
                  }}
                >
                  ×
                </button>
              </span>
            ))}
            <input
              ref={tagInputRef}
              id="editor-tags"
              className="ed-tag-input"
              value={tagDraft}
              onChange={(event) => handleTagInputChange(event.target.value)}
              onKeyDown={handleTagKeyDown}
              list={offers.id}
              onFocus={offers.load}
              onBlur={() => commitTagDraft(tagDraft)}
              placeholder={tags.length === 0 ? "Add a tag and press Enter" : "Add tag…"}
              autoComplete="off"
            />
            {offers.list}
          </div>
        </div>

        <div className="ed-field">
          <div className="ed-label-row">
            <label htmlFor="editor-body" className="ed-label">
              Body
            </label>
            <button
              type="button"
              className="ed-toggle"
              onClick={() => setPreview((value) => !value)}
            >
              {preview ? "Edit" : "Preview"}
            </button>
          </div>
          {preview ? (
            <div
              className="page-body ed-input editor-preview"
              // A wiki link opens in a new tab here: following it in this
              // tab would throw away the draft.
              onClick={(event) => {
                const to = wikiLinkClickTarget(event);
                if (to === null) return;
                event.preventDefault();
                window.open(APP_BASE + to, "_blank", "noopener");
              }}
              // Safe: renderMarkdown always runs its output through DOMPurify.
              dangerouslySetInnerHTML={{ __html: renderMarkdown(body, space) }}
            />
          ) : (
            <textarea
              id="editor-body"
              ref={bodyRef}
              className="ed-input editor-textarea"
              value={body}
              onChange={(event) => setBody(event.target.value)}
              spellCheck={false}
              required
            />
          )}
        </div>

        <div className="ed-hint">
          <b>Index line:</b> {indexDescription(body) || "(none yet)"}
        </div>
        <p className="muted ed-note">
          The first prose line becomes this engram's one-line description in the index.
        </p>

        {conflict && (
          <div className="ed-field">
            <label htmlFor="editor-latest" className="ed-label">
              Latest version (read-only)
            </label>
            <textarea
              id="editor-latest"
              className="ed-input editor-textarea compare-textarea"
              value={conflict.body}
              readOnly
            />
          </div>
        )}

        <div className="ed-field">
          <label htmlFor="editor-message" className="ed-label">
            Why this change? (optional)
          </label>
          <input
            id="editor-message"
            className="ed-input"
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            autoComplete="off"
          />
        </div>

        <div className="ed-toolbar">
          <button type="submit" className="ed-save" disabled={saving || !body}>
            {saving ? "Saving…" : "Save"}
          </button>
          {mode === "edit" && expectedVersion !== null && (
            <span className="ed-version-caption">
              v{expectedVersion} · saves as v{expectedVersion + 1}
            </span>
          )}
        </div>
      </form>
    </div>
  );
}
