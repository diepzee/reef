/**
 * A single engram, rendered from markdown to sanitized HTML.
 *
 * Engrams under `meta/` (protocol, persona) are protected: they update only
 * through their own dedicated tool, never the web editor, so this view
 * shows a note instead of an Edit link for them.
 *
 * The page bar's avatar stack reuses the same `useMembers` +
 * `useMembersSheet` mechanism as `SpaceView`'s whobar and `Sidebar`'s
 * active-space stack, so clicking it opens the one shared `MembersSheet`
 * (owned by `AppShell`) for this engram's space. The personal space has no
 * membership to administer — `useMembers` already returns `null` for it —
 * so the stack simply doesn't render there.
 */

import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { ApiError, apiGet, apiSend } from "../api";
import { artifactUrl, encodeSpace, engramAddress, engramUrl, resourceApiUrl } from "../resourceUrls";
import { NoteInvitation } from "../components/NoteInvitation";
import { AvatarStack } from "../components/Avatar";
import {
  EngramBody,
  EngramOutline,
  FoldAllButton,
  useEngramReading,
} from "../components/EngramOutline";
import { engramMetaSentence } from "../components/engramMeta";
import { TagLinks } from "../components/Tags";
import { OUTLINE_MIN_HEADINGS } from "../engramOutline";
import { useIndex } from "../IndexProvider";
import type { Engram } from "../types";
import { useMembers } from "../useMembers";
import { useMembersSheet } from "../useMembersSheet";

/** Path prefix reserved for protocol/persona engrams; not editable here. */
const PROTECTED_PREFIX = "meta/";

export default function EngramView() {
  const { space, path, error: addressError } = engramAddress(useLocation().pathname);
  const isPersonal = space === "personal";

  const [engram, setEngram] = useState<Engram | null>(null);
  const [error, setError] = useState<string | null>(null);

  const { members } = useMembers(space);
  const { openMembers } = useMembersSheet();
  const { refresh } = useIndex();
  const navigate = useNavigate();

  const reading = useEngramReading(space, path, engram?.body ?? null);

  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  async function removeEngram(engramPath: string) {
    setDeleting(true);
    setDeleteError(null);
    try {
      await apiSend("DELETE", resourceApiUrl("engrams", space, engramPath));
      await refresh();
      navigate(`/s/${encodeSpace(space)}`);
    } catch (failure) {
      setDeleting(false);
      setDeleteError(
        failure instanceof ApiError
          ? failure.detail || failure.message
          : "could not delete that engram",
      );
    }
  }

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

  const isProtected = engram.path.startsWith(PROTECTED_PREFIX);
  const hasOutline = reading.outline.length >= OUTLINE_MIN_HEADINGS;

  const text = (
    <div className="reading">
      <h1 className="reading-title">{engram.title || engram.path}</h1>
      <p className="reading-meta">
        {engramMetaSentence({
          space,
          personal: isPersonal,
          lastEditor: engram.last_editor,
          updated: engram.updated,
          version: engram.version,
        })}
      </p>
      {engram.dreaming && (
        <p className="reading-meta">
          Written by dreaming from {engram.dreaming.source_count} engrams on {engram.dreaming.date}.
          {engram.dreaming.out_of_date && " Out of date: read the sources before relying on this overview."}
        </p>
      )}
      {isProtected && (
        <p className="disclosure">
          Protected engram — the protocol and persona engrams update only
          through their own dedicated tool, not this editor.
        </p>
      )}
      <EngramBody reading={reading} />
      {engram.artifacts && (
        <div className="page-body">
          <h2>Artifacts made from this engram</h2>
          <ul>
            {engram.artifacts.map((made) => (
              <li key={made.artifact}>
                <Link to={artifactUrl(space, made.artifact)}>{made.title}</Link>
              </li>
            ))}
          </ul>
        </div>
      )}
      {engram.tags.length > 0 && (
        <div className="reading-tags">
          <TagLinks tags={engram.tags} />
        </div>
      )}
    </div>
  );

  return (
    <div>
      <div className="page-bar page-bar-sticky">
        <Link to={`/s/${encodeSpace(space)}`} className="page-bar-crumb">
          ‹ <b>{isPersonal ? "Personal" : space}</b>
        </Link>
        <span className="page-bar-cover" />
        {!isPersonal && members && (
          <AvatarStack
            people={members.members.map((member) => ({
              name: member.display_name,
              src: member.avatar,
            }))}
            onClick={() => openMembers(space)}
            ariaLabel={`Members of ${space}`}
          />
        )}
        <FoldAllButton reading={reading} />
        {!isProtected && (
          <Link
            to={engramUrl(space, engram.path, "e")}
            className="page-bar-edit"
            onClick={(event) => {
              if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
              // The editor opens at what was being read.
              event.preventDefault();
              navigate(engramUrl(space, engram.path, "e"), { state: { place: reading.place() } });
            }}
          >
            Edit
          </Link>
        )}
      </div>

      {hasOutline ? (
        // The table of contents comes first in the document, so it is also
        // first for the keyboard and for screen readers; app.css moves it
        // to the right of the text where there is room.
        <div className="reading-layout">
          <div className="reading-frame">
            <EngramOutline reading={reading} />
            {text}
          </div>
        </div>
      ) : (
        text
      )}

      {!isProtected && <NoteInvitation note={{ space, path: engram.path }} />}

      {/* At the foot, behind a confirm, and absent for meta/ — the same
          shape SpaceView gives leaving or destroying a space. */}
      {!isProtected && (
        <section className="page-danger">
          {deleteError && <div className="notice">{deleteError}</div>}
          {confirmingDelete ? (
            <>
              <p className="muted">
                This deletes <b>{engram.title || engram.path}</b> and its whole
                history, permanently. Files attached to it stay in the space.
              </p>
              <div className="ed-toolbar">
                <button
                  type="button"
                  className="danger"
                  disabled={deleting}
                  onClick={() => removeEngram(engram.path)}
                >
                  {deleting ? "Deleting…" : "Delete permanently"}
                </button>
                <button
                  type="button"
                  disabled={deleting}
                  onClick={() => setConfirmingDelete(false)}
                >
                  Cancel
                </button>
              </div>
            </>
          ) : (
            <button
              type="button"
              className="page-delete"
              onClick={() => setConfirmingDelete(true)}
            >
              Delete this engram…
            </button>
          )}
        </section>
      )}
    </div>
  );
}
