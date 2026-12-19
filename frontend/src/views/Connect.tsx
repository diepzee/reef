/**
 * How to point an AI assistant at this reef, as a short guided setup.
 *
 * Until this existed the app never mentioned it. Someone could be invited,
 * sign in, read their engrams in the browser and never learn that being read
 * and written by an assistant is the entire product — the instructions lived
 * only on the marketing site, which a signed-in member has no reason to
 * revisit.
 *
 * The page shows one step at a time, like slides: add files (only where
 * that feature is on), connect the assistant, tell it to start, and a last
 * slide that says it worked. One more step is optional: a text for the
 * assistant's standing instructions, so that it opens reef in every
 * conversation. reef cannot see whether that was done, so the person says so. A row of step buttons on top shows where you
 * are and lets you go to any step. reef ticks the last two steps itself
 * from `/api/connect`, which says whether this person's assistant has called
 * reef. Where that cannot be known the steps stay unticked and the page
 * does not claim to be waiting.
 *
 * The endpoint is derived from `window.location.origin` rather than written
 * down, so it is correct in local development and cannot drift if the domain
 * moves again (it already has once, from the Railway hostname to
 * reefwith.me, which silently broke every connector configured against the
 * old one).
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { apiGet, apiSend } from "../api";
import Jumpstart, { messageFor, START, summaryOfAll, type Progress } from "./Jumpstart";

const MCP_PATH = "/mcp";
const NO_FILES_KEY = "reef.connect.noFiles";
const NO_FILES_MESSAGE = "Load my reef index.";
const MEMORY_KEY = "reef.connect.memoryDone";
/** What a person pastes into their assistant's standing instructions. */
const MEMORY_TEXT =
  "I use reef as my long-term memory. At the start of every conversation, load my reef index before you answer, and follow the instructions it gives you. When a topic comes up that reef may know about, look it up in reef instead of guessing. If reef disagrees with what you remember about me from elsewhere, tell me and ask which is right.";
const POLL_MS = 4000;

type StepId = "files" | "connect" | "start" | "memory";
/** What is on screen: a step, or the last slide once all are done. */
type Slide = StepId | "done";
const TITLES: Record<StepId, string> = {
  files: "Add your files",
  connect: "Connect your assistant",
  start: "Tell your assistant to start",
  memory: "Make it your default memory",
};
/** Short names for the row of step buttons, where four must fit. */
const STOPS: Record<StepId, string> = {
  files: "Add files",
  connect: "Connect",
  start: "Start",
  memory: "Memory",
};
/** `GET /api/connect`: what reef knows about this person's assistant. */
type Status = { tracked: boolean; connected: boolean; started: boolean; feedback?: "waiting" | "ask" };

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

/** A copy button shown as an icon; it turns into a tick for two seconds. */
function CopyButton({ label, copied, onCopy }: { label: string; copied: boolean; onCopy: () => void }) {
  return (
    <button
      type="button"
      className={`guide-copy ${copied ? "copied" : ""}`}
      aria-label={copied ? "Copied" : label}
      title={copied ? "Copied" : label}
      onClick={onCopy}
    >
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {copied ? (
          <path d="M5 12.5 10 17.5 19 7" />
        ) : (
          <>
            <rect x="9" y="9" width="11" height="11" rx="2" />
            <path d="M5 15V6a2 2 0 0 1 2-2h9" />
          </>
        )}
      </svg>
    </button>
  );
}

/** One slide: a heading and its content, on screen only when it is the current one. */
function Panel({ title, shown, children }: { title: string; shown: boolean; children: React.ReactNode }) {
  return (
    // Hidden, not unmounted: the file drop listens for drops on the whole
    // page and keeps its uploads going while another slide is shown.
    <section className="guide-slide" hidden={!shown}>
      <h2>{title}</h2>
      {children}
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

function RecallFeedback() {
  const [state, setState] = useState<"ready" | "sending" | "done" | "closed" | "error">("ready");

  async function answer(useful: boolean) {
    setState("sending");
    try {
      const { recorded } = await apiSend<{ recorded: boolean }>("POST", "/api/connect/feedback", { useful });
      setState(recorded ? "done" : "closed");
    } catch {
      setState("error");
    }
  }

  if (state === "closed") return null;
  if (state === "done") return <p role="status">Thanks for the feedback.</p>;
  return (
    <div role="group" aria-labelledby="recall-question">
      <p id="recall-question">Was the first answer from your Reef memory helpful?</p>
      <button type="button" disabled={state === "sending"} onClick={() => answer(true)}>Yes</button>{" "}
      <button type="button" disabled={state === "sending"} onClick={() => answer(false)}>No</button>
      {state === "error" && <p role="alert">Couldn’t save your feedback. Please try again.</p>}
    </div>
  );
}

export default function Connect() {
  const endpoint = `${window.location.origin}${MCP_PATH}`;
  const [copied, setCopied] = useState("");
  // undefined until the file drop has said whether it is on.
  const [progress, setProgress] = useState<Progress | null | undefined>(undefined);
  const [status, setStatus] = useState<Status | null | undefined>(undefined);
  const [noFiles, setNoFiles] = useState(() => remembered(NO_FILES_KEY));
  const [memoryDone, setMemoryDone] = useState(() => remembered(MEMORY_KEY));
  const [open, setOpen] = useState<Slide | null>(null);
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
  const done: Record<StepId, boolean> = { files: filesDone, connect: connected, start: started, memory: memoryDone };
  // The optional step is not needed to be set up.
  const allDone = steps.every(step => done[step]);
  const afterStart: Slide = memoryDone ? "done" : "memory";

  // Ask what reef knows, and keep asking while a step can still tick itself.
  useEffect(() => {
    let active = true;
    let timer = 0;
    const deadline = Date.now() + 5 * 60_000;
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
          if (next.tracked && (!next.connected || !next.started ||
              (next.feedback === "waiting" && Date.now() < deadline))) again();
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

  // Show the first unfinished step once, when everything is known.
  useEffect(() => {
    if (settled.current || progress === undefined || status === undefined) return;
    settled.current = true;
    setOpen(steps.find(step => !done[step]) ?? "done");
  });

  // Move on when reef sees a step happen while the person is looking at it.
  useEffect(() => {
    if (settled.current && connected) setOpen(now => (now === "connect" ? "start" : now));
  }, [connected]);
  useEffect(() => {
    if (settled.current && started) setOpen(now => (now === "start" ? afterStart : now));
  }, [started]);
  const report = useCallback((next: Progress | null) => setProgress(next), []);
  // Files dragged in or chosen bring their step forward, wherever they land.
  const showFiles = useCallback(() => setOpen("files"), []);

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

  function finishMemory() {
    setMemoryDone(true);
    try {
      window.localStorage.setItem(MEMORY_KEY, "1");
    } catch {
      // Not remembered across visits; the choice still holds for this one.
    }
    setOpen("done");
  }

  const before = (step: StepId) => steps[steps.indexOf(step) - 1];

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

      {status?.feedback === "ask" && <RecallFeedback />}
      <ol className="guide-stepper">
        {[...steps, "memory" as const].map((step, index) => (
          <li key={step}>
            <button
              type="button"
              className={`guide-stop ${done[step] ? "done" : ""}`}
              aria-current={open === step ? "step" : undefined}
              onClick={() => setOpen(step)}
            >
              <span className="guide-num" aria-hidden="true">
                {done[step] ? "✓" : index + 1}
              </span>
              <span className="guide-stop-title">
                {STOPS[step]}
                {step === "memory" && !done[step] && <span className="guide-optional"> (optional)</span>}
                {done[step] && <span className="sr-only"> (done)</span>}
              </span>
            </button>
          </li>
        ))}
      </ol>

      {/* Rendered before it is known to be on, so that it can say so. */}
      <Panel title={TITLES.files} shown={open === "files"}>
        <Jumpstart onProgress={report} onAttention={showFiles} />
        <div className="guide-actions">
          <button type="button" className="primary" disabled={!hasFiles} onClick={() => setOpen("connect")}>
            Continue
          </button>
          {!hasFiles && (
            <button type="button" className="guide-link" onClick={skipFiles}>
              I have no files. Skip this step.
            </button>
          )}
        </div>
      </Panel>

      <Panel title={TITLES.connect} shown={open === "connect"}>
        <p>You do this once. This is the address Claude needs.</p>
        <div className="connect-url">
          <code>{endpoint}</code>
          <CopyButton label="Copy address" copied={copied === "endpoint"} onCopy={() => void copy("endpoint", endpoint)} />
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
          paid Claude plan. Claude can then reach everything you can. What it
          reads is sent to whoever runs it; <a href="/privacy">the privacy page</a>{" "}
          says what <span className="reef-name">reef</span> itself does.
        </p>
        <details className="guide-help">
          <summary>If it does not connect</summary>
          <p>
            Two things account for nearly every failure. If you added{" "}
            <span className="reef-name">reef</span> before and it stopped
            working, remove the connector and add it again — an old one may
            point at a previous address. And if sign-in is refused, the address
            you used in Claude is not the one that was invited.
          </p>
        </details>
        {tracked && (
          <Waiting
            done={connected}
            waiting="Waiting for your assistant's first call. Do the next step to make it. This page updates by itself."
            happened="Your assistant has used reef."
          />
        )}
        <div className="guide-actions">
          <button type="button" className="primary" onClick={() => setOpen("start")}>
            Continue
          </button>
          {before("connect") && (
            <button type="button" onClick={() => setOpen(before("connect")!)}>
              Back
            </button>
          )}
        </div>
      </Panel>

      <Panel title={TITLES.start} shown={open === "start"}>
        {hasFiles ? (
          <>
            <p>
              Paste this message into a new conversation. Your assistant
              proposes up to ten engrams and saves nothing before you say yes.
            </p>
            <div className="jumpstart-message">
              <p>{START}</p>
              <CopyButton label="Copy message" copied={copied === "message"} onCopy={() => void copy("message", messageFor(batches))} />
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
              <CopyButton label="Copy message" copied={copied === "message"} onCopy={() => void copy("message", NO_FILES_MESSAGE)} />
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
        <div className="guide-actions">
          {allDone && (
            <button type="button" className="primary" onClick={() => setOpen(afterStart)}>
              Continue
            </button>
          )}
          <button type="button" onClick={() => setOpen("connect")}>
            Back
          </button>
        </div>
      </Panel>

      <Panel title={TITLES.memory} shown={open === "memory"}>
        <p>
          This step is optional. Without it, your assistant uses{" "}
          <span className="reef-name">reef</span> when you ask it to. With it,
          your assistant opens <span className="reef-name">reef</span> at the
          start of every conversation.
        </p>
        <ol className="connect-steps">
          <Instruction n={1}>Copy this text.</Instruction>
        </ol>
        <div className="jumpstart-message">
          <p>{MEMORY_TEXT}</p>
          <CopyButton label="Copy text" copied={copied === "memory"} onCopy={() => void copy("memory", MEMORY_TEXT)} />
        </div>
        <ol className="connect-steps" start={2}>
          <Instruction n={2}>
            In the Claude app, open <strong>Settings</strong> and find the box
            for your personal instructions to Claude.
          </Instruction>
          <Instruction n={3}>Paste the text there and save.</Instruction>
        </ol>
        <p className="muted">
          <span className="reef-name">reef</span> cannot see your assistant's
          settings, so tell it here when you are done.
        </p>
        <div className="guide-actions">
          <button type="button" className="primary" onClick={finishMemory}>
            I have done this
          </button>
          <button type="button" onClick={() => setOpen("done")}>
            Not now
          </button>
        </div>
      </Panel>

      {open === "done" && <Panel title="You are set up" shown>
        <p>
          Your assistant now remembers through <span className="reef-name">reef</span>.
          What it saves appears in the <Link to="/index">Index</Link>.
        </p>
        <p className="muted">
          {hasFiles && `${summaryOfAll(batches)}. `}
          To add <span className="reef-name">reef</span> on another device or to
          add files, choose a step above.
        </p>
        {!memoryDone && (
          <p className="muted">
            One optional step is left:{" "}
            <button type="button" className="guide-link guide-link-inline" onClick={() => setOpen("memory")}>
              make reef your default memory
            </button>
            .
          </p>
        )}
      </Panel>}
    </div>
  );
}
