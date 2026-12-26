/** Tags on screen: as links, on the page of one thing, and for several at once. */

import { useId, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, apiGet } from "../api";
import { changeTags, hasTag, tagHref, type Tagged } from "../tags";

/** The server's limit on one tag. */
const TAG_CHARS = 60;

/** Say why a change failed, in the server's words where it has some. */
function reasonOf(failure: unknown): string {
  return (failure instanceof ApiError && failure.detail) || "Could not change the tags.";
}

/** Each tag as a link to everything that has it; past `most` only how many more. */
export function TagLinks({ tags = [], most = Infinity }: { tags?: string[]; most?: number }) {
  if (tags.length === 0) return null;
  const more = tags.slice(most);
  return (
    <span className="tag-links">
      {tags.slice(0, most).map((tag) => (
        <Link key={tag} to={tagHref(tag)} className="reading-tag" title={`Everything tagged ${tag}`}>
          {tag}
        </Link>
      ))}
      {more.length > 0 && (
        <span className="muted" title={more.join(", ")}>
          +{more.length}
        </span>
      )}
    </span>
  );
}

/**
 * Offer the tags already used in some spaces, in the field that names this list.
 *
 * They load when somebody starts to type a tag: `load` goes on the field's focus.
 */
export function useTagOffers(spaces: string[], without: string[] = []) {
  const id = useId();
  const [used, setUsed] = useState<Record<string, string[]>>({});

  /** A field without offers still works, so a failure stays silent. */
  function load() {
    apiGet<{ tags?: Record<string, string[]> }>("/api/tags").then(
      (found) => setUsed(found.tags ?? {}),
      () => {},
    );
  }

  const offers = [...new Set(spaces.flatMap((space) => used[space] ?? []))].filter(
    (tag) => !hasTag(without, tag),
  );
  const list = (
    <datalist id={id}>
      {offers.map((tag) => (
        <option key={tag} value={tag} />
      ))}
    </datalist>
  );
  return { id, load, list };
}

/** The tags of one file or artifact on its own page; a change is saved at once. */
export function TagEditor({ thing, space, tags = [], mayWrite, onChange }: {
  /** Its reference: `team/file/<key>` or `team/artifact/<id>`. */
  thing: string;
  space: string;
  tags?: string[];
  mayWrite: boolean;
  onChange: (tags: string[]) => void;
}) {
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const offers = useTagOffers([space], tags);

  if (!mayWrite) return <TagLinks tags={tags} />;

  async function change(what: { add?: string[]; remove?: string[] }) {
    setBusy(true);
    setError(null);
    try {
      const [changed] = await changeTags([thing], what);
      onChange(changed!.tags);
      if (what.add) setDraft("");
    } catch (failure) {
      setError(reasonOf(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="tag-editor">
      {tags.map((tag) => (
        <span key={tag} className="ed-tag-chip">
          <Link to={tagHref(tag)} title={`Everything tagged ${tag}`}>
            {tag}
          </Link>
          <button
            type="button"
            className="ed-tag-remove"
            aria-label={`Remove tag ${tag}`}
            disabled={busy}
            onClick={() => void change({ remove: [tag] })}
          >
            ×
          </button>
        </span>
      ))}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (draft.trim() && !busy) void change({ add: draft.split(",") });
        }}
      >
        <input
          className="ed-tag-input"
          aria-label="Add a tag"
          placeholder="Add tag…"
          autoComplete="off"
          maxLength={TAG_CHARS}
          list={offers.id}
          value={draft}
          onFocus={offers.load}
          onChange={(event) => setDraft(event.target.value)}
        />
        {offers.list}
        {draft.trim() && (
          <button type="submit" disabled={busy}>
            Add
          </button>
        )}
      </form>
      {error && (
        <div role="alert" className="notice">
          {error}
        </div>
      )}
    </div>
  );
}

/** The form that tags everything that was selected in a list. */
export function TagMany({ what, things, spaces, onDone, onCancel }: {
  what: "file" | "artifact";
  /** The references of what was selected. */
  things: string[];
  /** The spaces they are in, whose tags are offered. */
  spaces: string[];
  onDone: (tagged: Tagged[]) => void;
  onCancel: () => void;
}) {
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const offers = useTagOffers(spaces);

  async function change(which: "add" | "remove") {
    setBusy(true);
    setError(null);
    try {
      onDone(await changeTags(things, { [which]: draft.split(",") }));
    } catch (failure) {
      setError(reasonOf(failure));
      setBusy(false);
    }
  }

  const ready = !busy && draft.trim() !== "";
  return (
    <form
      className="files-move"
      aria-label={`Tag ${what}s`}
      onSubmit={(event) => {
        event.preventDefault();
        if (ready) void change("add");
      }}
    >
      <label>
        Tag {things.length} {things.length === 1 ? what : `${what}s`}
        <input
          autoFocus
          aria-label="Tag"
          placeholder="Type a tag"
          autoComplete="off"
          maxLength={TAG_CHARS}
          list={offers.id}
          value={draft}
          onFocus={offers.load}
          onChange={(event) => setDraft(event.target.value)}
        />
        {offers.list}
      </label>
      <button type="submit" className="primary" disabled={!ready}>
        Add tag
      </button>
      <button type="button" disabled={!ready} onClick={() => void change("remove")}>
        Remove tag
      </button>
      <button type="button" disabled={busy} onClick={onCancel}>
        Cancel
      </button>
      {error && (
        <div role="alert" className="notice">
          {error}
        </div>
      )}
    </form>
  );
}
