/**
 * Where an invitation link to a space lands: `/invited/{space id}`.
 *
 * The link names the space by id, because every member has their own name
 * for it. This asks the server what the signed-in person calls that space
 * and goes there. Somebody signed out never gets this far — the first API
 * call sends them to sign in, and they come back here afterwards.
 *
 * The server answers only for a member. For everybody else it says "not
 * found", the same as for a space that does not exist, so this page can
 * show nothing about the space, its members or who was invited — it does
 * not know any of it. All it can honestly say is which address the reader
 * is signed in with, and that an invitation works only for its own address.
 *
 * Only that "not found" means so. A server error or a dropped connection
 * says nothing about whose invitation it is, so it gets its own plain
 * "could not open" state with a way to try again.
 */

import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { ApiError, apiGet } from "../api";
import { useMe } from "../useMe";
import type { InvitedSpace } from "../types";

export default function Invited() {
  const { spaceId = "" } = useParams();
  const navigate = useNavigate();
  const { me } = useMe();
  const [outcome, setOutcome] = useState<"opening" | "refused" | "failed">("opening");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setOutcome("opening");
    apiGet<InvitedSpace>(`/api/invited/${encodeURIComponent(spaceId)}`)
      .then((found) => {
        if (!cancelled) {
          navigate(`/s/${encodeURIComponent(found.space)}`, { replace: true });
        }
      })
      .catch((err) => {
        // A 401 is already being handled by apiGet's redirect to the login
        // route.
        if (err instanceof ApiError && err.status === 401) return;
        if (cancelled) return;
        // Only "not found" means there is no space here for this person.
        setOutcome(err instanceof ApiError && err.status === 404 ? "refused" : "failed");
      });
    return () => {
      cancelled = true;
    };
  }, [spaceId, navigate, attempt]);

  if (outcome === "opening") return <p className="muted">Opening your invitation…</p>;

  if (outcome === "failed") {
    return (
      <div>
        <div className="export-head">
          <h1>Could not open this invitation</h1>
          <p className="muted">
            Something went wrong on the way. The invitation itself is not affected.
          </p>
        </div>
        <button type="button" onClick={() => setAttempt((count) => count + 1)}>
          Try again
        </button>
      </div>
    );
  }

  return (
    <div>
      <div className="export-head">
        <h1>This invitation is for another address</h1>
        <p className="muted">
          {me ? (
            <>You are signed in as <strong>{me.email}</strong>. </>
          ) : null}
          An invitation works only for the address it was sent to.
        </p>
      </div>
      <p>
        Sign out, open the link again, and sign in with the address the
        invitation names. If this is that address, the invitation may have
        been withdrawn — ask the person who invited you.
      </p>
      <p>
        <Link to="/">Go to your spaces</Link>
      </p>
    </div>
  );
}
