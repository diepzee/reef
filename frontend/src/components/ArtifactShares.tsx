/**
 * Share creation form and active share list on an artifact page.
 *
 * Writers can create a view-only link or a named e-mail share (`view`,
 * `comment`, or `edit`) and stop active shares. Non-writing members see
 * the list only.
 */

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type FormEvent } from "react";

import { ApiError, apiGet, apiSend } from "../api";
import { readTime, relativeTime } from "../relativeTime";
import { resourceApiUrl } from "../resourceUrls";
import type {
  ArtifactShare,
  ArtifactSharesResponse,
  CreatedArtifactShare,
  ShareLevel,
} from "../types";

export const SHARE_LEVEL_LABELS: Record<ShareLevel, string> = {
  view: "View",
  comment: "Comment",
  contribute: "Contribute",
  edit: "Edit",
};

function formatDate(iso: string): string {
  const date = readTime(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const two = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
}

function isEnded(share: ArtifactShare): boolean {
  if (!share.expires_at) return false;
  const at = readTime(share.expires_at).getTime();
  return !Number.isNaN(at) && at <= Date.now();
}

function shareErrorText(failure: unknown, fallback: string): string {
  return failure instanceof ApiError ? failure.detail || fallback : fallback;
}

export function useArtifactShares(space: string, id: string) {
  const [data, setData] = useState<ArtifactSharesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const address = `${resourceApiUrl("artifacts", space, id)}/shares`;

  const reload = useCallback(() => {
    return Promise.resolve()
      .then(() => apiGet<ArtifactSharesResponse>(address))
      .then((loaded) => {
        if (loaded && Array.isArray(loaded.shares)) {
          setData(loaded);
          setError(null);
        }
      })
      .catch((failure: unknown) => {
        setError(shareErrorText(failure, "Could not load shares."));
      });
  }, [address]);

  useEffect(() => {
    void reload();
  }, [reload]);

  return { data, error, reload };
}

export function ArtifactShares({
  space,
  id,
  currentVersion,
  keepsData = false,
  data,
  loadError,
  reload,
  formOpen,
  onCloseForm,
}: {
  space: string;
  id: string;
  currentVersion: number;
  keepsData?: boolean;
  data: ArtifactSharesResponse | null;
  loadError: string | null;
  reload: () => Promise<void>;
  formOpen: boolean;
  onCloseForm: () => void;
}) {
  const [target, setTarget] = useState<"link" | "email">("link");
  const [email, setEmail] = useState("");
  const [level, setLevel] = useState<ShareLevel>("view");
  const [showsData, setShowsData] = useState(false);
  const [versionMode, setVersionMode] = useState<"latest" | "fixed">("latest");
  const [endMode, setEndMode] = useState<"none" | "date">("none");
  const [endDate, setEndDate] = useState("");
  const [busy, setBusy] = useState(false);
  const [stoppingId, setStoppingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [created, setCreated] = useState<CreatedArtifactShare[]>([]);
  const [copiedText, setCopiedText] = useState<string | null>(null);

  // Closing the share form hides any one-time link box left on screen.
  useEffect(() => {
    if (!formOpen) {
      setCreated([]);
      setCopiedText(null);
      setShowsData(false);
    }
  }, [formOpen]);

  // Open, the section lies over the page: take the keyboard along, and back.
  const sectionRef = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (!formOpen) return;
    const opener = document.activeElement;
    sectionRef.current?.querySelector("input")?.focus();
    return () => {
      if (opener instanceof HTMLElement) opener.focus();
    };
  }, [formOpen]);

  // On a phone the answer comes below the fold of the sheet.
  useEffect(() => {
    if (created.length === 0) return;
    sectionRef.current?.querySelector(".share-created")?.scrollIntoView?.({ block: "nearest" });
  }, [created]);

  // A new link is shown once, so only the Close button may put it away.
  // A layout effect, because Escape can come right after the link is drawn.
  const mayDismiss = formOpen && created.length === 0;
  useLayoutEffect(() => {
    if (!mayDismiss) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onCloseForm();
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [mayDismiss, onCloseForm]);

  useEffect(() => {
    if (!keepsData) {
      setShowsData(false);
      setLevel((cur) => (cur === "contribute" ? "comment" : cur));
    }
  }, [keepsData]);

  if (!data && !loadError) return null;

  const shares = data?.shares ?? [];
  const blocked = data?.blocked ?? false;
  const mayShare = data?.may_share ?? false;
  const liveShares = shares.filter((share) => share.stopped_at === null && !isEnded(share));
  const earlierShares = shares.filter((share) => share.stopped_at !== null || isEnded(share));

  const showSection = formOpen || blocked || shares.length > 0 || created.length > 0 || loadError !== null;
  if (!showSection) return null;

  const effectiveLevel: ShareLevel = target === "link" ? "view" : level;
  const fixedVersionAllowed = effectiveLevel !== "edit" && effectiveLevel !== "contribute";
  const address = `${resourceApiUrl("artifacts", space, id)}/shares`;
  const artifactsPageUrl = `${window.location.origin}/app/artifacts`;

  async function create(event: FormEvent) {
    event.preventDefault();
    setActionError(null);
    const trimmedEmail = target === "email" ? email.trim() : null;
    if (target === "email" && !trimmedEmail) {
      setActionError("Enter an e-mail address.");
      return;
    }
    let expiresAt: string | null = null;
    if (endMode === "date") {
      if (!endDate) {
        setActionError("Choose an end date.");
        return;
      }
      // The end of that day where the person is.
      expiresAt = new Date(`${endDate}T23:59:59`).toISOString();
    }
    setBusy(true);
    try {
      const payload: Record<string, unknown> = {
        email: trimmedEmail,
        level: effectiveLevel,
        version: fixedVersionAllowed && versionMode === "fixed" ? currentVersion : null,
        expires_at: expiresAt,
      };
      if (target === "link" && keepsData) {
        payload.shows_data = showsData;
      }
      const made = await apiSend<CreatedArtifactShare>("POST", address, payload);
      setCreated((earlier) => [made, ...earlier]);
      setCopiedText(null);
      setEmail("");
      await reload();
    } catch (failure) {
      setActionError(shareErrorText(failure, "Could not create that share."));
    } finally {
      setBusy(false);
    }
  }

  async function stop(share: ArtifactShare) {
    setStoppingId(share.id);
    setActionError(null);
    try {
      await apiSend("DELETE", `/api/shares/${encodeURIComponent(share.id)}`);
      setCreated((earlier) => earlier.filter((made) => made.id !== share.id));
      await reload();
    } catch (failure) {
      setActionError(shareErrorText(failure, "Could not stop that share."));
    } finally {
      setStoppingId(null);
    }
  }

  function copyValue(value: string, label: string) {
    Promise.resolve()
      .then(() => navigator.clipboard.writeText(value))
      .then(
        () => setCopiedText(label),
        () => setCopiedText("Could not copy"),
      );
  }

  return (
    <>
      {formOpen && (
        <div
          className="mbs-scrim mbs-scrim-open"
          onClick={mayDismiss ? onCloseForm : undefined}
          aria-hidden="true"
        />
      )}
      <section
        ref={sectionRef}
        className={`artifact-shares ${formOpen ? "mbs-sheet mbs-sheet-open" : ""}`}
        role={formOpen ? "dialog" : undefined}
        aria-modal={formOpen ? true : undefined}
        aria-label="Sharing"
      >
        <h2>Sharing</h2>
        {loadError && <div className="notice">{loadError}</div>}
        {blocked && (
          <div className="notice" role="status">
            Sharing is blocked for this artifact.
          </div>
        )}

        {mayShare && !blocked && formOpen && (
          <form className="share-form" onSubmit={create}>
            <fieldset className="share-fieldset">
              <legend>Who can open it</legend>
              <label className="share-radio">
                <input
                  type="radio"
                  name="share-target"
                  value="link"
                  checked={target === "link"}
                  onChange={() => {
                    setTarget("link");
                    setLevel("view");
                  }}
                />
                <span>Anyone with a link (view only)</span>
              </label>
              <label className="share-radio">
                <input
                  type="radio"
                  name="share-target"
                  value="email"
                  checked={target === "email"}
                  onChange={() => setTarget("email")}
                />
                <span>One e-mail address</span>
              </label>
            </fieldset>

            {target === "link" && keepsData && (
              <div className="share-field-group">
                <label className="share-radio">
                  <input
                    type="checkbox"
                    checked={showsData}
                    onChange={(event) => setShowsData(event.target.checked)}
                  />
                  <span>Show saved shared data</span>
                </label>
                <p className="muted share-note">
                  Off by default. People with the link can read shared data, never change it.
                </p>
              </div>
            )}

            {target === "email" && (
              <div className="share-field-group">
                <label className="share-label">
                  <span>E-mail address</span>
                  <input
                    type="email"
                    required
                    placeholder="name@example.com"
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                  />
                </label>

                <fieldset className="share-fieldset">
                  <legend>What they can do</legend>
                  <label className="share-radio">
                    <input
                      type="radio"
                      name="share-level"
                      value="view"
                      checked={level === "view"}
                      onChange={() => setLevel("view")}
                    />
                    <span>View</span>
                  </label>
                  <label className="share-radio">
                    <input
                      type="radio"
                      name="share-level"
                      value="comment"
                      checked={level === "comment"}
                      onChange={() => setLevel("comment")}
                    />
                    <span>Comment</span>
                  </label>
                  {keepsData && (
                    <label className="share-radio">
                      <input
                        type="radio"
                        name="share-level"
                        value="contribute"
                        checked={level === "contribute"}
                        onChange={() => {
                          setLevel("contribute");
                          setVersionMode("latest");
                        }}
                      />
                      <span>Contribute</span>
                    </label>
                  )}
                  <label className="share-radio">
                    <input
                      type="radio"
                      name="share-level"
                      value="edit"
                      checked={level === "edit"}
                      onChange={() => {
                        setLevel("edit");
                        setVersionMode("latest");
                      }}
                    />
                    <span>Edit</span>
                  </label>
                  {keepsData ? (
                    <p className="muted share-note">
                      {level === "view" && "This person can read the saved shared data."}
                      {level === "comment" &&
                        "This person will see the names of people who comment, and can read the saved shared data."}
                      {level === "contribute" &&
                        "This person will see the names of people who comment, and can read and change the saved shared data (not the artifact itself)."}
                      {level === "edit" &&
                        "This person will see the names of people who comment, and can read and change the saved shared data."}
                    </p>
                  ) : (
                    (level === "comment" || level === "edit") && (
                      <p className="muted share-note">
                        This person will see the names of people who comment.
                      </p>
                    )
                  )}
                </fieldset>
              </div>
            )}

            <fieldset className="share-fieldset">
              <legend>Version</legend>
              {fixedVersionAllowed ? (
                <>
                  <label className="share-radio">
                    <input
                      type="radio"
                      name="share-version"
                      value="latest"
                      checked={versionMode === "latest"}
                      onChange={() => setVersionMode("latest")}
                    />
                    <span>Latest version</span>
                  </label>
                  <label className="share-radio">
                    <input
                      type="radio"
                      name="share-version"
                      value="fixed"
                      checked={versionMode === "fixed"}
                      onChange={() => setVersionMode("fixed")}
                    />
                    <span>This version (v{currentVersion})</span>
                  </label>
                </>
              ) : (
                <p className="muted share-note">
                  {effectiveLevel === "contribute"
                    ? "Contribute always follows the latest version."
                    : "Edit always follows the latest version."}
                </p>
              )}
            </fieldset>

            <fieldset className="share-fieldset">
              <legend>End date</legend>
              <label className="share-radio">
                <input
                  type="radio"
                  name="share-end"
                  value="none"
                  checked={endMode === "none"}
                  onChange={() => setEndMode("none")}
                />
                <span>No end date</span>
              </label>
              <label className="share-radio">
                <input
                  type="radio"
                  name="share-end"
                  value="date"
                  checked={endMode === "date"}
                  onChange={() => setEndMode("date")}
                />
                <span>Ends on a date</span>
              </label>
              {endMode === "date" && (
                <input
                  type="date"
                  aria-label="End date"
                  required
                  value={endDate}
                  onChange={(event) => setEndDate(event.target.value)}
                />
              )}
            </fieldset>

            {actionError && <div className="notice">{actionError}</div>}

            <div className="ed-toolbar">
              <button type="submit" disabled={busy}>
                {busy ? "Creating…" : target === "link" ? "Create link" : "Share"}
              </button>
              <button type="button" disabled={busy} onClick={onCloseForm}>
                Close
              </button>
            </div>
          </form>
        )}

        {created.map((made) => (
          <div key={made.id} className="share-created" role="status">
            {made.url ? (
              <>
                <p>
                  This link cannot be shown again. Anyone who has it can open this artifact.
                </p>
                <div className="share-created-row">
                  <code>{made.url}</code>
                  <button type="button" onClick={() => copyValue(made.url!, made.id)}>
                    {copiedText === made.id ? "Copied" : "Copy link"}
                  </button>
                </div>
              </>
            ) : (
              <>
                <p>
                  Reef sends no e-mail. Pass on the address of the Artifacts page so{" "}
                  <b>{made.email}</b> can open it under Shared with you:
                </p>
                <div className="share-created-row">
                  <code>{artifactsPageUrl}</code>
                  <button
                    type="button"
                    onClick={() => copyValue(artifactsPageUrl, made.id)}
                  >
                    {copiedText === made.id ? "Copied" : "Copy address"}
                  </button>
                </div>
              </>
            )}
          </div>
        ))}

        {!formOpen && actionError && <div className="notice">{actionError}</div>}

        {liveShares.length > 0 ? (
          <ul className="page-rows">
            {liveShares.map((share) => (
              <ShareRow
                key={share.id}
                share={share}
                mayShare={mayShare}
                stoppingId={stoppingId}
                onStop={stop}
              />
            ))}
          </ul>
        ) : (
          formOpen && earlierShares.length === 0 && <p className="muted">No shares yet.</p>
        )}

        {earlierShares.length > 0 && (
          <details className="earlier-shares">
            <summary>Earlier shares ({earlierShares.length})</summary>
            <ul className="page-rows">
              {earlierShares.map((share) => (
                <ShareRow
                  key={share.id}
                  share={share}
                  mayShare={false}
                  stoppingId={stoppingId}
                  onStop={stop}
                />
              ))}
            </ul>
          </details>
        )}
      </section>
    </>
  );
}

function ShareRow({
  share,
  mayShare,
  stoppingId,
  onStop,
}: {
  share: ArtifactShare;
  mayShare: boolean;
  stoppingId: string | null;
  onStop: (share: ArtifactShare) => void;
}) {
  const ended = isEnded(share);
  const stopped = share.stopped_at !== null;
  const live = !stopped && !ended;
  const suffix = stopped ? " (stopped)" : ended ? " (ended)" : "";

  return (
    <li className="page-row artifact-share-row">
      <span className="page-row-text">
        <span className="page-row-title">
          {share.email ?? "Anyone with the link"}
          {suffix}
        </span>
        <span className="page-row-desc">
          {SHARE_LEVEL_LABELS[share.level]} ·{" "}
          {share.version === null ? "Latest version" : `Version ${share.version}`} ·{" "}
          {share.expires_at ? `Ends ${formatDate(share.expires_at)}` : "No end date"}
          {share.email === null && share.shows_data ? " · Shows saved data" : ""}
        </span>
      </span>
      <span className="page-row-when">
        {relativeTime(share.created_at)}
        {share.created_by_name && ` · ${share.created_by_name}`}
      </span>
      {mayShare && live && (
        <button type="button" disabled={stoppingId === share.id} onClick={() => onStop(share)}>
          {stoppingId === share.id ? "Stopping…" : "Stop"}
        </button>
      )}
    </li>
  );
}
