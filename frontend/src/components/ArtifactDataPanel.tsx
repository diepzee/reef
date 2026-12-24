/**
 * Consent question and reader controls for artifacts that keep data
 * (Stage 5, RUG-210).
 *
 * The question always renders in the app itself, before any iframe exists, so
 * a hostile artifact can never click, cover, or forge it. Author names are
 * rendered strictly as text.
 */

import { useState } from "react";

import type { ArtifactDataState } from "../types";

export const WITHOUT_SAVING_NOTICE = "Nothing is saved. Do not enter anything private.";

export function formatConsentAuthors(authors: (string | null)[] | null, isShared: boolean): string {
  if (isShared || authors === null) return "somebody else";
  const seen = new Set<string>();
  const names: string[] = [];
  for (const author of authors) {
    const label = author && author.trim() ? author : "someone who left";
    if (!seen.has(label)) {
      seen.add(label);
      names.push(label);
    }
  }
  if (names.length === 0) return "somebody else";
  if (names.length === 1) return names[0]!;
  if (names.length === 2) return `${names[0]} and ${names[1]}`;
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

export function consentQuestionText(authors: (string | null)[] | null, isShared: boolean): string {
  const who = formatConsentAuthors(authors, isShared);
  return `This artifact can remember what you enter. It was made or changed by ${who}. In Chrome and Safari, a dishonest maker could receive what you enter. Allow it?`;
}

export function ArtifactDataQuestion({
  authors,
  isShared,
  notice = null,
  onAllow,
  onWithoutSaving,
}: {
  authors: (string | null)[] | null;
  isShared: boolean;
  notice?: string | null;
  onAllow: () => Promise<void>;
  onWithoutSaving: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleAllow() {
    setBusy(true);
    setError(null);
    try {
      await onAllow();
    } catch {
      setError("Could not save your choice right now. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="artifact-data-question" aria-label="Allow saved data">
      <p className="artifact-data-question-text">{consentQuestionText(authors, isShared)}</p>
      {notice && (
        <div className="notice" role="status">
          {notice}
        </div>
      )}
      {error && (
        <div className="notice" role="alert">
          {error}
        </div>
      )}
      <div className="ed-toolbar">
        <button type="button" className="ed-save" disabled={busy} onClick={() => void handleAllow()}>
          {busy ? "Allowing…" : "Allow"}
        </button>
        <button type="button" disabled={busy} onClick={onWithoutSaving}>
          Show without saving
        </button>
      </div>
    </section>
  );
}

export function ArtifactDataBar({
  data,
  withoutSaving,
  versionConflict,
  onAllow,
  onStopAllowing,
  onEraseMine,
  onEraseShared,
  onReload,
}: {
  data: ArtifactDataState;
  withoutSaving: boolean;
  versionConflict: boolean;
  onAllow: () => Promise<void>;
  onStopAllowing: () => Promise<void>;
  onEraseMine: () => Promise<void>;
  onEraseShared: () => Promise<void>;
  onReload: () => void;
}) {
  const [confirmTarget, setConfirmTarget] = useState<"mine" | "shared" | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function runAction(
    key: string,
    action: () => Promise<void>,
    doneText: string | null,
    failText: string,
  ) {
    setBusy(key);
    setError(null);
    setStatus(null);
    try {
      await action();
      setConfirmTarget(null);
      if (doneText) setStatus(doneText);
    } catch {
      setError(failText);
    } finally {
      setBusy(null);
    }
  }

  const isOff = data.consent === "off";
  const summaryText = isOff
    ? "This version does not keep data, but saved data or permission from an earlier version is still here."
    : data.may_write_shared
      ? "This artifact keeps data. It can save entries for you, or shared entries that everyone with access sees."
      : "This artifact keeps data. It can save entries for you and read shared entries.";

  return (
    <section className="artifact-data-controls" aria-label="Saved data controls">
      {versionConflict && !isOff && (
        <div className="notice artifact-data-conflict" role="alert">
          <span>A newer version of this artifact was saved. Reload to use saved data.</span>
          <button type="button" onClick={onReload}>
            Reload
          </button>
        </div>
      )}

      {withoutSaving && !isOff && (
        <div className="notice artifact-data-notice" role="status">
          <span>{WITHOUT_SAVING_NOTICE}</span>
          <button
            type="button"
            disabled={busy !== null}
            onClick={() =>
              void runAction(
                "allow",
                onAllow,
                null,
                "Could not save your choice right now. Try again.",
              )
            }
          >
            {busy === "allow" ? "Allowing…" : "Allow saving"}
          </button>
        </div>
      )}

      <div className="artifact-data-bar">
        <p className="artifact-data-summary">{summaryText}</p>
        <div className="artifact-data-actions">
          <button
            type="button"
            disabled={busy !== null}
            onClick={() => {
              setError(null);
              setStatus(null);
              setConfirmTarget((prev) => (prev === "mine" ? null : "mine"));
            }}
          >
            Erase my data
          </button>
          {data.may_write_shared && (
            <button
              type="button"
              disabled={busy !== null}
              onClick={() => {
                setError(null);
                setStatus(null);
                setConfirmTarget((prev) => (prev === "shared" ? null : "shared"));
              }}
            >
              Erase shared data
            </button>
          )}
          {(data.consent === "allowed" || isOff) && (
            <button
              type="button"
              disabled={busy !== null}
              onClick={() =>
                void runAction(
                  "stop",
                  onStopAllowing,
                  isOff ? "Permission has been removed." : null,
                  "Could not stop allowing saved data right now. Try again.",
                )
              }
            >
              {busy === "stop" ? "Stopping…" : "Stop allowing"}
            </button>
          )}
        </div>
      </div>

      {confirmTarget === "mine" && (
        <div className="artifact-data-confirm" role="region" aria-label="Confirm erasing your data">
          <p className="muted">Erase all data you saved in this artifact?</p>
          <div className="ed-toolbar">
            <button
              type="button"
              className="danger"
              disabled={busy !== null}
              onClick={() =>
                void runAction(
                  "erase-mine",
                  onEraseMine,
                  "Your saved data has been erased.",
                  "Could not erase your saved data right now. Try again.",
                )
              }
            >
              {busy === "erase-mine" ? "Erasing…" : "Erase my data now"}
            </button>
            <button
              type="button"
              disabled={busy !== null}
              onClick={() => setConfirmTarget(null)}
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {confirmTarget === "shared" && (
        <div className="artifact-data-confirm" role="region" aria-label="Confirm erasing shared data">
          <p className="muted">Erase shared data for everyone who opens this artifact?</p>
          <div className="ed-toolbar">
            <button
              type="button"
              className="danger"
              disabled={busy !== null}
              onClick={() =>
                void runAction(
                  "erase-shared",
                  onEraseShared,
                  "Shared data has been erased.",
                  "Could not erase shared data right now. Try again.",
                )
              }
            >
              {busy === "erase-shared" ? "Erasing…" : "Erase shared data now"}
            </button>
            <button
              type="button"
              disabled={busy !== null}
              onClick={() => setConfirmTarget(null)}
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {status && (
        <p className="muted artifact-data-status" role="status">
          {status}
        </p>
      )}
      {error && (
        <div className="notice" role="alert">
          {error}
        </div>
      )}
    </section>
  );
}
