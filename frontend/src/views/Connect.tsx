/**
 * How to point an AI assistant at this reef, as a short guided setup.
 *
 * Until this existed the app never mentioned it. Someone could be invited,
 * sign in, read their engrams in the browser and never learn that being read
 * and written by an assistant is the entire product — the instructions lived
 * only on the marketing site, which a signed-in member has no reason to
 * revisit.
 *
 * The page is a list of steps, one open at a time: add files (only where
 * that feature is on), connect the assistant, tell it to start. reef ticks
 * the last two itself from `/api/connect`, which says whether this person's
 * assistant has called reef. Where that cannot be known the steps stay
 * unticked and the page does not claim to be waiting.
 *
 * The endpoint is derived from `window.location.origin` rather than written
 * down, so it is correct in local development and cannot drift if the domain
 * moves again (it already has once, from the Railway hostname to
 * reefwith.me, which silently broke every connector configured against the
 * old one).
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { apiGet } from "../api";
import Jumpstart, { messageFor, START, summaryOfAll, type Progress } from "./Jumpstart";

const MCP_PATH = "/mcp";
const NO_FILES_KEY = "reef.connect.noFiles";
const NO_FILES_MESSAGE = "Load my reef index.";
const POLL_MS = 4000;

type StepId = "files" | "connect" | "start";
/** `GET /api/connect`: what reef knows about this person's assistant. */
type Status = { tracked: boolean; connected: boolean; started: boolean };

/** Read a remembered choice; private browsing may refuse storage. */
function remembered(key: string): boolean {
  try {
    return window.localStorage.getItem(key) === "1";
  } catch {
    return false;
  }
}

/** One numbered instruction inside a step. */
function Instruction({ n, children }: { n: number; children: React.ReactNode }) {
  return (
    <li className="connect-step">
      <span className="connect-step-n" aria-hidden="true">
        {n}
      </span>
      <span>{children}</span>
    </li>
  );
}

/** One step of the setup: a heading that opens and closes its body. */
function Step({
  n,
  title,
  summary,
  done,
  open,
  onToggle,
  children,
}: {
  n: number;
  title: string;
  summary: string;
  done: boolean;
  open: boolean;
  onToggle: () => void;
  children: React.ReactNode;
}) {
  return (
    <section className={`guide-step ${open ? "open" : ""} ${done ? "done" : ""}`}>
      <h2>
        <button type="button" className="guide-head" aria-expanded={open} onClick={onToggle}>
          <span className="guide-num" aria-hidden="true">
            {done ? "✓" : n}
          </span>
          <span className="guide-titles">
            <span className="guide-title">
              {title}
              {done && <span className="sr-only"> (done)</span>}
            </span>
            <span className="guide-summary">{summary}</span>
          </span>
        </button>
      </h2>
      {/* Hidden, not unmounted: the file drop listens for drops on the whole
          page and keeps its uploads going while its step is closed. */}
      <div className="guide-body" hidden={!open}>
        {children}
      </div>
    </section>
  );
}

/** A line that says what reef is waiting for, or that it happened. */
function Waiting({ done, waiting, happened }: { done: boolean; waiting: string; happened: string }) {
  return (
    <p className={`guide-state ${done ? "done" : ""}`} role="status">
      <span className="guide-dot" aria-hidden="true" />
      {done ? happened : waiting}
    </p>
  );
}

export default function Connect() {
  const endpoint = `${window.location.origin}${MCP_PATH}`;
  const [copied, setCopied] = useState("");
  // undefined until the file drop has said whether it is on.
  const [progress, setProgress] = useState<Progress | null | undefined>(undefined);
  const [status, setStatus] = useState<Status | null | undefined>(undefined);
  const [noFiles, setNoFiles] = useState(() => remembered(NO_FILES_KEY));
  const [open, setOpen] = useState<StepId | null>(null);
  const settled = useRef(false);
  // Whether the status was ever answered. Only then is a failure retried,
  // so a server without this route is not asked every few seconds.
  const everKnown = useRef(false);

  const batches = progress?.batches ?? [];
  const fileCount = batches.reduce((sum, batch) => sum + batch.files.length, 0);
  const hasFiles = batches.some(batch => batch.files.some(file => file.ref));
  const tracked = status?.tracked ?? false;
  const connected = status?.connected ?? false;
  const started = status?.started ?? false;
  const filesDone = hasFiles || noFiles;
  const steps: StepId[] = progress ? ["files", "connect", "start"] : ["connect", "start"];
  const done: Record<StepId, boolean> = { files: filesDone, connect: connected, start: started };
  const allDone = steps.every(step => done[step]);

  // Ask what reef knows, and keep asking while a step can still tick itself.
  useEffect(() => {
    let active = true;
    let timer = 0;
    const again = () => {
      timer = window.setTimeout(ask, POLL_MS);
    };
    const ask = () => {
      // A tab nobody is looking at does not ask; it resumes when shown.
      if (document.visibilityState === "hidden") return again();
      apiGet<Status>("/api/connect").then(
        next => {
          if (!active) return;
          everKnown.current = true;
          setStatus(next);
          if (next.tracked && !(next.connected && next.started)) again();
        },
        () => {
          if (!active) return;
          // Not knowing only costs the ticks; the instructions still work.
          // What was known stays, and a later answer may still tick a step.
          setStatus(known => known ?? null);
          if (everKnown.current) again();
        },
      );
    };
    ask();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
    // A new file drop makes the last step wait again, so start asking again.
  }, [fileCount]);

  // Open the first unfinished step once, when everything is known.
  useEffect(() => {
    if (settled.current || progress === undefined || status === undefined) return;
    settled.current = true;
    setOpen(steps.find(step => !done[step]) ?? null);
  });

  // Move on when reef sees a step happen while the person is looking at it.
  useEffect(() => {
    if (settled.current && connected) setOpen(now => (now === "connect" ? "start" : now));
  }, [connected]);
  useEffect(() => {
    if (settled.current && started) setOpen(now => (now === "start" ? null : now));
  }, [started]);
  const report = useCallback((next: Progress | null) => setProgress(next), []);
  // Files dragged in or chosen bring their step forward, wherever they land.
  const showFiles = useCallback(() => setOpen("files"), []);
  const toggle = (step: StepId) => setOpen(now => (now === step ? null : step));

  /** Copy a text, and say so on the button that was pressed for two seconds. */
  async function copy(what: string, text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(what);
      window.setTimeout(() => setCopied(""), 2000);
    } catch {
      // Clipboard access is refused in some browsers and on insecure
      // origins. The text is on screen and selectable either way, so this
      // failing changes nothing the person cannot do by hand.
      setCopied("");
    }
  }

  function skipFiles() {
    setNoFiles(true);
    try {
      window.localStorage.setItem(NO_FILES_KEY, "1");
    } catch {
      // Not remembered across visits; the choice still holds for this one.
    }
    setOpen("connect");
  }

  const number = (step: StepId) => steps.indexOf(step) + 1;

  return (
    <div>
      <div className="export-head">
        <h1>
          Add <span className="reef-name">reef</span> to Claude
        </h1>
        <p className="muted">
          <span className="reef-name">reef</span> is built to be read and written
          by an assistant. Connect it once and Claude can remember with you.
        </p>
      </div>

      {allDone && (
        <div className="guide-finished" role="status">
          <strong>You are set up.</strong> Your assistant now remembers through{" "}
          <span className="reef-name">reef</span>. What it saves appears in the{" "}
          <Link to="/index">Index</Link>. The steps stay here if you need them
          again.
        </div>
      )}

      {/* Rendered before it is known to be on, so that it can say so. Its
          step shows only once it has. */}
      <div hidden={!progress}>
        <Step
          n={number("files")}
          title="Add your files"
          summary={
            hasFiles || fileCount
              ? summaryOfAll(batches)
              : noFiles
                ? "Skipped. You can still add files here."
                : "Optional. Gives your assistant something to start from."
          }
          done={filesDone}
          open={open === "files"}
          onToggle={() => toggle("files")}
        >
          <Jumpstart onProgress={report} onAttention={showFiles} />
          <div className="guide-actions">
            {hasFiles ? (
              <button type="button" className="primary" onClick={() => setOpen("connect")}>
                Continue
              </button>
            ) : (
              !noFiles && (
                <button type="button" className="guide-link" onClick={skipFiles}>
                  I have no files. Skip this step.
                </button>
              )
            )}
          </div>
        </Step>
      </div>

      <Step
        n={number("connect")}
        title="Connect your assistant"
        summary={
          connected
            ? "Your assistant has used reef."
            : "You do this once. It works on every device."
        }
        done={connected}
        open={open === "connect"}
        onToggle={() => toggle("connect")}
      >
        <p>This is the address Claude needs.</p>
        <div className="connect-url">
          <code>{endpoint}</code>
          <button type="button" className="primary" onClick={() => void copy("endpoint", endpoint)}>
            {copied === "endpoint" ? "Copied" : "Copy"}
          </button>
        </div>
        <ol className="connect-steps">
          <Instruction n={1}>
            In the Claude app, open <strong>Settings → Connectors</strong>, then{" "}
            <strong>Add custom connector</strong>.
          </Instruction>
          <Instruction n={2}>Paste the address.</Instruction>
          <Instruction n={3}>
            Sign in when Claude asks — use the same address you signed in here
            with, or it will not recognise you.
          </Instruction>
        </ol>
        <p className="muted">
          Works on desktop, web, and the mobile app. Custom connectors need a
          paid Claude plan.
        </p>
        {tracked && (
          <Waiting
            done={connected}
            waiting="Waiting for your assistant's first call. Do the next step to make it. This page updates by itself."
            happened="Your assistant has used reef."
          />
        )}
        {!connected && (
          <div className="guide-actions">
            <button type="button" className="primary" onClick={() => setOpen("start")}>
              Continue
            </button>
          </div>
        )}
      </Step>

      <Step
        n={number("start")}
        title="Tell your assistant to start"
        summary={
          started
            ? hasFiles
              ? "Your assistant has used reef since you added your files."
              : "Your assistant has used reef."
            : "One message in a new conversation."
        }
        done={started}
        open={open === "start"}
        onToggle={() => toggle("start")}
      >
        {hasFiles ? (
          <>
            <p>
              Paste this message into a new conversation. Your assistant
              proposes up to ten engrams and saves nothing before you say yes.
            </p>
            <div className="jumpstart-message">
              <p>{START}</p>
              <button type="button" className="primary" onClick={() => void copy("message", messageFor(batches))}>
                {copied === "message" ? "Copied" : "Copy message"}
              </button>
            </div>
            <p className="muted">
              The copied message also lists your files, so that your assistant
              can find them.
            </p>
          </>
        ) : (
          <>
            <p>Paste this message into a new conversation to check that it worked.</p>
            <div className="jumpstart-message">
              <p>{NO_FILES_MESSAGE}</p>
              <button type="button" className="primary" onClick={() => void copy("message", NO_FILES_MESSAGE)}>
                {copied === "message" ? "Copied" : "Copy message"}
              </button>
            </div>
          </>
        )}
        {tracked && (
          <Waiting
            done={started}
            waiting="Waiting for your assistant to open reef. This page updates by itself."
            happened="Your assistant is working with reef."
          />
        )}
      </Step>

      <div className="export-card">
        <div className="export-card-copy">
          <h2>If it does not connect</h2>
          <p>
            Two things account for nearly every failure. If you added{" "}
            <span className="reef-name">reef</span> before and it stopped
            working, remove the connector and add it again — an old one may
            point at a previous address. And if sign-in is refused, the address
            you used in Claude is not the one that was invited.
          </p>
        </div>
      </div>

      <div className="export-card">
        <div className="export-card-copy">
          <h2>What Claude can reach</h2>
          <p>
            Everything you can: your personal engrams and every space you belong
            to. Engrams your assistant reads are sent to whoever runs it, and
            their privacy terms cover that exchange —{" "}
            <a href="/privacy">the privacy page</a> says what{" "}
            <span className="reef-name">reef</span> itself does and does not do.
          </p>
        </div>
      </div>
    </div>
  );
}
