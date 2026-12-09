/**
 * A single space: its engrams, and — for a shared space — a "whobar" summarizing
 * who can see it, whose avatar stack and "Manage" link open the shared
 * `MembersSheet` (owned by `AppShell`, reached via `useMembersSheet`).
 *
 * The personal space has no membership to administer, so the members
 * fetch is skipped entirely for it (`useMembers` already treats "personal"
 * as no-space) and the whobar shows a plain "only you" instead.
 *
 * Leaving and deleting a space live in `MembersSheet`'s danger zone, with the
 * rest of what one does *to* a space rather than *in* it.
 */

import { Link, useParams } from "react-router-dom";

import { AvatarStack } from "../components/Avatar";
import { LookPicker } from "../components/LookPicker";
import { OutsideModelSetting } from "../components/OutsideModelSetting";
import { useIndex } from "../IndexProvider";
import { relativeTime } from "../relativeTime";
import { useMembers } from "../useMembers";
import { useMembersSheet } from "../useMembersSheet";

export default function SpaceView() {
  const { space = "" } = useParams<{ space: string }>();
  const isPersonal = space === "personal";

  const { index, error: indexError } = useIndex();
  const { members, error: membersError } = useMembers(space);
  const { openMembers } = useMembersSheet();

  const thisSpace = index?.spaces.find((entry) => entry.alias === space);

  return (
    <div>
      <div className="hero">
        <h1 className="hero-title">{space}</h1>
        {thisSpace && (
          <Link to={`/s/${space}/new`} className="page-new">
            + New engram
          </Link>
        )}
      </div>

      {indexError && <div className="notice">{indexError}</div>}
      {!indexError && index === null && <p className="muted">Loading…</p>}

      {isPersonal ? (
        <div className="whobar">
          <span className="whobar-lbl">only you</span>
        </div>
      ) : (
        <div className="whobar">
          {membersError && <span className="notice">{membersError}</span>}
          {!membersError && members === null && (
            <span className="muted">Loading…</span>
          )}
          {members && (
            <>
              <AvatarStack
                people={members.members.map((member) => ({
                  name: member.display_name,
                  src: member.avatar,
                }))}
                onClick={() => openMembers(space)}
                ariaLabel={`Members of ${space}`}
              />
              <span className="whobar-lbl">
                {members.members.length}{" "}
                {members.members.length === 1
                  ? "member sees everything"
                  : "members see everything"}
              </span>
              {members.is_owner && (
                <button
                  type="button"
                  className="whobar-manage"
                  onClick={() => openMembers(space)}
                >
                  Manage
                </button>
              )}
            </>
          )}
        </div>
      )}

      {thisSpace && (
        <>
          <div className="section-label">Engrams</div>
          <ul className="page-rows">
            {thisSpace.engrams.length === 0 && (
              <li className="muted page-rows-empty">No engrams yet.</li>
            )}
            {thisSpace.engrams.map((engram) => (
              <li key={engram.path} className="page-row">
                <Link to={`/s/${space}/engram/${engram.path}`} className="page-row-link">
                  <span className="page-row-text">
                    <span className="page-row-title">{engram.title || engram.path}</span>
                    {engram.description && (
                      <span className="page-row-desc">{engram.description}</span>
                    )}
                  </span>
                  <span className="page-row-when">
                    {relativeTime(engram.updated)}
                    {engram.last_editor && ` · ${engram.last_editor}`}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
          {/*
            The personal space is the one place this stays in the page body:
            it has no roster, so no "Manage" and no sheet to move it into.
            Every shared space reaches the same control from Manage instead —
            and carries the heading and note that the sheet provides there,
            since `LookPicker` renders only the two rows.
          */}
          {isPersonal && (
            <>
              <div className="section-label">Appearance</div>
              <p className="muted look-note">
                Only you. Nobody else can see this space at all.
              </p>
              <LookPicker alias={space} />
            </>
          )}
        </>
      )}

      <OutsideModelSetting key={space} alias={space} />
    </div>
  );
}
