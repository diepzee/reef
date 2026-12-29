/**
 * The engram editor: loads an existing engram, then hands off to {@link EngramEditor}.
 *
 * `EngramEditor` itself is exported for reuse: `NewEngram` renders it directly
 * in create mode, once a valid path has been chosen, so there is exactly
 * one editing UI and one save/conflict code path for both create and edit.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { ApiError, apiGet, apiSend } from "../api";
import { encodeSpace, engramAddress, engramUrl, resourceApiUrl } from "../resourceUrls";
import { BodyEditor, BodyTools } from "../components/BodyEditor";
import { useTagOffers } from "../components/Tags";
import { useIndex } from "../IndexProvider";
import type { LinkOffer, LiveEditor, ReadingPlace } from "../liveEditor";
import { OUTLINE_MIN_HEADINGS } from "../engramOutline";
import { renderMarkdownBlocks } from "../markdown";
import { indexDescription } from "../summary";
import type { Engram } from "../types";
import { useSeenFrom } from "../useSeenFrom";
import { useUnsavedGuard } from "../useUnsavedGuard";

export default function Editor() {
  const { pathname, state } = useLocation();
  const { space, path, error: addressError } = engramAddress(pathname);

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
      place={state?.place}
    />
  );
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
  initialFolder?: string;
  /** Where the reader was on the reading page. */
  place?: ReadingPlace;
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
  initialFolder,
  place,
}: EngramEditorProps) {
  const navigate = useNavigate();
  const { index, refresh } = useIndex();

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
  const [editor, setEditor] = useState<LiveEditor | null>(null);
  const [expectedVersion, setExpectedVersion] = useState<number | null>(initialVersion);

  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [conflict, setConflict] = useState<Conflict | null>(null);

  const tagInputRef = useRef<HTMLInputElement | null>(null);

  const [started] = useState({ title, tags, body });
  useSeenFrom();
  useUnsavedGuard(
    title !== started.title || body !== started.body || tagDraft.trim() !== "" ||
      tags.join() !== started.tags.join(),
  );

  // A shared space must not point into somebody's personal one: the others
  // cannot follow that, and the server does not keep such a link.
  const linkable = useMemo<LinkOffer[]>(
    () => (index?.spaces ?? [])
      .filter((each) => space === "personal" || each.alias !== "personal")
      .flatMap((each) => each.engrams
        .filter((engram) => each.alias !== space || engram.path !== path)
        .map((engram) => ({ space: each.alias, path: engram.path, title: engram.title }))),
    [index, space, path],
  );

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

  /** What a save sends, with a tag that is not finished yet. */
  const draft = useRef({ body, title, tags });
  draft.current = { body, title, tags: mergeTagList(tags, tagDraft) };

  async function handleSave(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setSaveError(null);
    let version = expectedVersion;
    try {
      let sent;
      setTags(draft.current.tags);
      setTagDraft("");
      // Writing goes on while a save runs, so save again until nothing is left.
      do {
        sent = draft.current;
        const saved = await apiSend<Engram>("PUT", resourceApiUrl("engrams", space, path), {
          ...sent,
          message,
          expected_version: version,
          ...(mode === "create" && version === 0 && initialFolder ? { folder_id: initialFolder } : {}),
        });
        version = saved.version;
        setExpectedVersion(version);
        await refresh();
      } while (JSON.stringify(sent) !== JSON.stringify(draft.current));
      navigate(engramUrl(space, path));
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        if (mode === "create" && !version) {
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

  // As wide as the reading page with its table of contents, so nothing moves.
  const [wide] = useState(
    () => renderMarkdownBlocks(initialBody, space).filter((block) => block.kind === "heading").length >= OUTLINE_MIN_HEADINGS,
  );

  const back = mode === "create" ? `/s/${encodeSpace(space)}` : engramUrl(space, path);

  return (
    <form onSubmit={handleSave} className={wide ? "ed-wide" : undefined}>
      <div className="ed-bar">
        <div className="page-bar">
          <Link to={`/s/${encodeSpace(space)}`} className="page-bar-crumb">
            ‹ <b>{space === "personal" ? "Personal" : space}</b>
          </Link>
          <span className="page-bar-cover" />
          <Link to={back} className="ed-cancel">Cancel</Link>
          <button type="submit" className="ed-save" disabled={saving || !body}>
            {saving ? "Saving…" : "Save"}
          </button>
        </div>
        <div className="ed-bar-tools">
          <BodyTools editor={editor} />
          <input
            className="ed-input"
            aria-label="Why this change? (optional)"
            placeholder="Why this change? (optional)"
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            autoComplete="off"
          />
        </div>
      </div>

      {saveError && <div role="alert" className="notice">{saveError}</div>}
      {conflict && (
        <div role="alert" className="ed-conflict">
          Someone saved this engram while you were editing (now v{conflict.version}).
          Your text is kept; the latest version is below it, for comparison.
        </div>
      )}

      <div className="reading">
        <h1 className="sr-only">{mode === "create" ? "New engram" : `Edit ${path}`}</h1>
        <input
          className="reading-title ed-title"
          aria-label="Title"
          placeholder="Title"
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          autoComplete="off"
        />
        <p className="reading-meta">
          {space}/{path}
          {mode === "edit" && expectedVersion !== null && (
            <> · v{expectedVersion} · saves as v{expectedVersion + 1}</>
          )}
        </p>

        <BodyEditor
          space={space}
          body={body}
          offers={linkable}
          place={place}
          describedBy="editor-index-line"
          onChange={setBody}
          onReady={setEditor}
        />

        <div className="ed-tag-box ed-tags" onClick={() => tagInputRef.current?.focus()}>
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
            aria-label="Tags"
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

        <div className="ed-hint" id="editor-index-line">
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
      </div>
    </form>
  );
}
