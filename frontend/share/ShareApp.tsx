/**
 * Public shared-artifact page served at `GET /a#<token>`.
 *
 * Reads the token only from `location.hash`, sends it in the JSON body of
 * `POST /api/shared/link` (and `POST /api/shared/link/report`), and keeps it
 * nowhere else: never in storage, `document.title`, any link, or the console.
 */

import { useEffect, useMemo, useState } from "react";

import {
  createPublicLinkStorageBridge,
  createRejectedStorageBridge,
} from "../src/artifactStorage";
import {
  INLINE_PREVIEWED,
  UNSHOWN_PLURALS,
  isFrameKind,
  kindName,
  type ReportReason,
} from "../src/artifactSvg";
import { ArtifactPreview } from "../src/components/ArtifactPreview";
import { ReportArtifact } from "../src/components/ReportArtifact";
import type { PublicArtifactDataState } from "../src/types";

export interface PublicSharedArtifact {
  title: string;
  description: string;
  kind: string;
  source: string;
  version: number;
  created_at: string;
  view_origin: string | null;
  data?: PublicArtifactDataState | null;
}

export const REFUSAL_TEXT =
  "This link does not work. It may have been stopped, or it has ended.";
export const FAULT_TEXT =
  "Reef could not open this page right now. Check your connection and try again.";
export const RATE_LIMITED_TEXT =
  "Many people are opening shared pages right now. Try again in a minute.";
export const VISITOR_DISCLAIMER =
  "Made by somebody who uses Reef. Reef did not check it.";

type Tab = "preview" | "source";
type LoadState = "loading" | "ready" | "refused" | "rate_limited" | "fault";

function readHashToken(): string {
  const raw = window.location.hash.replace(/^#/, "").trim();
  return raw;
}

export function ShareApp() {
  const [token, setToken] = useState<string>(() => readHashToken());
  const [artifact, setArtifact] = useState<PublicSharedArtifact | null>(null);
  const [loadState, setLoadState] = useState<LoadState>(() =>
    token === "" ? "refused" : "loading",
  );
  const [attempt, setAttempt] = useState(0);
  const [tab, setTab] = useState<Tab | null>(null);
  const [fullWindow, setFullWindow] = useState(false);
  const [copied, setCopied] = useState("Copy source");
  const [versionConflict, setVersionConflict] = useState(false);

  useEffect(() => {
    function onHashChange() {
      const next = readHashToken();
      setToken((prev) => {
        if (next === prev) return prev;
        setArtifact(null);
        setTab(null);
        setFullWindow(false);
        setCopied("Copy source");
        setLoadState(next === "" ? "refused" : "loading");
        return next;
      });
    }
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  useEffect(() => {
    if (!token) {
      setLoadState("refused");
      return;
    }
    let cancelled = false;
    setArtifact(null);
    setVersionConflict(false);
    setLoadState("loading");
    fetch("/api/shared/link", {
      method: "POST",
      credentials: "omit",
      referrerPolicy: "no-referrer",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token }),
    })
      .then((response) => {
        if (response.status === 429) {
          if (!cancelled) setLoadState("rate_limited");
          return null;
        }
        if (!response.ok) {
          if (!cancelled) setLoadState(response.status >= 500 ? "fault" : "refused");
          return null;
        }
        return response.json() as Promise<PublicSharedArtifact>;
      })
      .then((loaded) => {
        if (cancelled || loaded === null) return;
        setArtifact(loaded);
        setLoadState("ready");
        document.title = loaded.title ? `${loaded.title} — Reef` : "Reef";
      })
      .catch(() => {
        if (!cancelled) setLoadState("fault");
      });
    return () => {
      cancelled = true;
    };
  }, [token, attempt]);

  useEffect(() => {
    if (!fullWindow) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setFullWindow(false);
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [fullWindow]);

  async function report(reason: ReportReason): Promise<void> {
    const response = await fetch("/api/shared/link/report", {
      method: "POST",
      credentials: "omit",
      referrerPolicy: "no-referrer",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, reason }),
    });
    if (!response.ok) throw new Error("report failed");
  }

  const viewOrigin = artifact?.view_origin || null;
  const keepsData = artifact?.data != null;
  const showsData = artifact?.data?.shows === true;
  const artifactVersion = artifact?.version ?? 0;
  const storageBridge = useMemo(() => {
    if (!keepsData) return undefined;
    if (showsData) {
      return createPublicLinkStorageBridge({
        token,
        version: artifactVersion,
        onVersionConflict: () => setVersionConflict(true),
      });
    }
    return createRejectedStorageBridge("Saved data is not shared on this link.");
  }, [keepsData, showsData, token, artifactVersion]);

  const previewed =
    artifact !== null &&
    (INLINE_PREVIEWED.includes(artifact.kind) ||
      (isFrameKind(artifact.kind) && viewOrigin !== null));
  const tabs: Tab[] = previewed ? ["preview", "source"] : ["source"];
  const shown = tab && tabs.includes(tab) ? tab : tabs[0]!;

  return (
    <div className="share-page">
      <header className="share-topbar">
        <span className="share-brand">reef</span>
        <p className="share-disclaimer">{VISITOR_DISCLAIMER}</p>
      </header>

      <main className="share-main">
        {loadState === "rate_limited" ? (
          <div className="notice" role="status">
            {RATE_LIMITED_TEXT}
          </div>
        ) : loadState === "fault" ? (
          <div className="notice" role="status">
            <p>{FAULT_TEXT}</p>
            <button type="button" onClick={() => setAttempt((n) => n + 1)}>
              Try again
            </button>
          </div>
        ) : loadState === "refused" ? (
          <div className="notice" role="status">
            {REFUSAL_TEXT}
          </div>
        ) : artifact === null ? (
          <p className="muted">Loading…</p>
        ) : (
          <>
            <div className="share-head">
              <div>
                <h1 className="share-title">{artifact.title}</h1>
                <p className="share-meta">
                  {kindName(artifact.kind)} · v{artifact.version}
                </p>
              </div>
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
            {artifact.description && <p className="share-desc">{artifact.description}</p>}

            <div className="artifact-tabs-row">
              <div className="segview" role="group" aria-label="Show">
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
                <button type="button" onClick={() => setFullWindow(true)}>
                  Full window
                </button>
              )}
            </div>

            {versionConflict && (
              <div className="notice artifact-data-conflict" role="alert">
                <span>A newer version of this artifact was saved. Reload to view its saved data.</span>
                <button
                  type="button"
                  onClick={() => {
                    setVersionConflict(false);
                    setAttempt((n) => n + 1);
                  }}
                >
                  Reload
                </button>
              </div>
            )}

            {keepsData && (
              <p className="disclosure">
                {showsData
                  ? "This page shows saved shared data. Nothing you enter here is saved."
                  : "Saved data is not shared on this link. Nothing you enter here is saved."}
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
                    keepsData={keepsData}
                    dataEnabled={keepsData}
                    storageBridge={storageBridge}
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

            <footer className="share-footer">
              <ReportArtifact onSubmit={report} />
            </footer>
          </>
        )}
      </main>
    </div>
  );
}
