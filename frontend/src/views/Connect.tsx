/** Guided setup. A connector call proves connectivity. Only the person
 * can compare the answer with the source and verify it. */
import { useMe } from "../useMe";
import { useIndex } from "../IndexProvider";
import { assistants, factSource, fileSources, Instructions, SaveFact, type Assistant, type Source } from "./FirstMemory";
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
  files: "Give Reef something to remember",
  connect: "Connect your assistant",
  start: "Check your first answer",
  memory: "Make it your default memory",
};
/** Short names for the row of step buttons, where four must fit. */
const STOPS: Record<StepId, string> = {
  files: "Save",
  connect: "Connect",
  start: "Check",
  memory: "Memory",
};
/** `GET /api/connect`: what reef knows about this person's assistant. */
type Status = { tracked: boolean; connected: boolean; started: boolean; feedback?: "waiting" | "ask"; confirmed?: boolean };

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

function RecallFeedback({ record, onAnswer }: { record: boolean; onAnswer: (yes: boolean) => void }) {
  const [state, setState] = useState<"ready" | "sending" | "closed" | "error">("ready");

  async function answer(useful: boolean) {
    setState("sending");
    try {
      if (record) {
        const { recorded } = await apiSend<{ recorded: boolean }>("POST", "/api/connect/feedback", { useful });
        if (!recorded) {
          setState("closed");
          return;
        }
      }
      onAnswer(useful);
    } catch {
      setState("error");
    }
  }

  if (state === "closed") return <p role="status">Feedback is closed. Refresh to see the latest setup status.</p>;
  return (
    <div role="group" aria-labelledby="recall-question">
      <p id="recall-question">Did the answer match your source and help you?</p>
      <button type="button" disabled={state === "sending"} onClick={() => answer(true)}>Yes</button>{" "}
      <button type="button" disabled={state === "sending"} onClick={() => answer(false)}>No</button>
      {state === "error" && <p role="alert">Couldn’t save your feedback. Please try again.</p>}
    </div>
  );
}

/** Resume from the signed-in person’s index without putting private text in browser storage. */
export function ConnectPage() {
  const { index, error, refresh } = useIndex();
  const { me } = useMe();
  const personal = index?.spaces.find(space => space.alias === "personal");
  const fact = personal?.engrams.filter(note => /^first-fact-[a-f0-9-]{36}\.md$/.test(note.path))
    .sort((a,b) => b.updated.localeCompare(a.updated))[0];
  if (!index && !error) return <p role="status">Loading setup…</p>;
  return <Connect key={me?.person_id} account={me?.person_id} initial={fact && factSource(fact)} refresh={refresh} />;
}

export default function Connect({ initial, refresh, account = "" }: { account?: string; initial?: Source; refresh?: () => Promise<void> }) {
  const [fact, setFact] = useState(initial);
  const [picked, setChoice] = useState<"fact" | "file">();
  const [selected, setSelected] = useState("");
  const [assistant, setAssistant] = useState<Assistant>(() => {
    try {
      const previous = window.localStorage.getItem("reef.connect.assistant." + account);
      return assistants.find(item => item === previous) ?? "Claude";
    } catch { return "Claude"; }
  });
  function chooseAssistant(name: Assistant) {
    setAssistant(name);
    try { window.localStorage.setItem("reef.connect.assistant." + account, name); }
    catch { /* The current session still works without local storage. */ }
  }
  const [verified, setVerified] = useState<boolean>();
  const [retry, setRetry] = useState(0);
  const [offline, setOffline] = useState(false);
  const [another, setAnother] = useState(false);
  const endpoint = `${window.location.origin}${MCP_PATH}`;
  const [copied, setCopied] = useState("");
  // undefined until the file drop has said whether it is on.
  const [progress, setProgress] = useState<Progress | null | undefined>(undefined);
  const [status, setStatus] = useState<Status | null | undefined>(undefined);
  const [noFiles, setNoFiles] = useState(() => remembered(NO_FILES_KEY + account));
  const [memoryDone, setMemoryDone] = useState(() => remembered(MEMORY_KEY + account));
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
  const readable = fileSources(progress);
  const file = readable.find(item => item.href === selected) ?? readable.at(-1);
  const choice = picked ?? (fact || !fileCount ? "fact" : "file");
  const source = choice === "file" && progress ? file : fact;
  // A second file can finish reading while the person is in another app.
  // Keep the copied question and the comparison link on the same source.
  useEffect(() => {
    if (open === "start" && choice === "file" && file && !selected) setSelected(file.href);
  }, [open, choice, file?.href, selected]);
  const filesDone = Boolean(source) || noFiles || (started && !status?.feedback);
  const checking = Boolean(source || status?.feedback || verified !== undefined);
  const checked = verified === true || (status?.confirmed && !another) || (!checking && started);
  const steps: StepId[] = ["files", "connect", "start"];
  const done: Record<StepId, boolean> = { files: filesDone, connect: connected, start: checked, memory: memoryDone };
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
          setOffline(false);
          everKnown.current = true;
          setStatus(next);
          if (next.tracked && (!next.connected || !next.started ||
              (next.feedback === "waiting" && Date.now() < deadline))) again();
        },
        () => {
          if (!active) return;
          // Not knowing only costs the ticks; the instructions still work.
          // What was known stays, and a later answer may still tick a step.
          setOffline(true);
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
  }, [fileCount, retry]);

  // Show the first unfinished step once, when everything is known.
  useEffect(() => {
    if (settled.current || progress === undefined || status === undefined) return;
    settled.current = true;
    setOpen(status?.feedback === "ask" && !source ? "start" : steps.find(step => !done[step]) ?? "done");
  });

  // Move on when reef sees a step happen while the person is looking at it.
  useEffect(() => {
    if (settled.current && connected && !another) setOpen(now => (now === "connect" ? "start" : now));
  }, [connected, another]);
  useEffect(() => {
    if (settled.current && started && !checking && !another) setOpen(now => (now === "start" ? afterStart : now));
  }, [started, checking, another]);
  const report = useCallback((next: Progress | null) => setProgress(next), []);
  // Files dragged in or chosen bring their step forward, wherever they land.
  const showFiles = useCallback(() => {
    setOpen("files");
    setChoice("file");
    setSelected("");
    setVerified(undefined);
  }, []);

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
      window.localStorage.setItem(NO_FILES_KEY + account, "1");
    } catch {
      // Not remembered across visits; the choice still holds for this one.
    }
    setOpen("connect");
  }

  function finishMemory() {
    setMemoryDone(true);
    try {
      window.localStorage.setItem(MEMORY_KEY + account, "1");
    } catch {
      // Not remembered across visits; the choice still holds for this one.
    }
    setOpen("done");
  }

  function tryAnother() {
    chooseAssistant(assistant === "Claude" ? "ChatGPT" : "Claude");
    setAnother(true);
    setVerified(undefined);
    setOpen("connect");
  }

  const before = (step: StepId) => steps[steps.indexOf(step) - 1];

  return (
    <div>
      <div className="export-head">
        <h1>
          Get started with <span className="reef-name">reef</span>
        </h1>
        <p className="muted">Save something you know, then ask for it in a fresh conversation.</p>
      </div>
      {offline && <p role="alert">Couldn’t check your connection. <button onClick={() => setRetry(n => n + 1)}>Retry connection check</button></p>}
      <ol className="guide-stepper">
        {[...steps, "memory" as const].map((step, index) => (
          <li key={step}>
            <button
              type="button"
              className={`guide-stop ${done[step] ? "done" : ""}`}
              aria-label={STOPS[step] + (done[step] ? " (done)" : step === "memory" ? " (optional)" : "")}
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
        {progress && <div className="source-options">
          <button aria-pressed={choice === "fact"} onClick={() => {setChoice("fact"); setVerified(undefined);}}>Save one fact</button>
          <button aria-pressed={choice === "file"} onClick={showFiles}>Use a file</button>
        </div>}
        <div hidden={Boolean(progress && choice === "file")}>
        {fact
          ? <p>Saved in Personal · <a href={fact.href} target="_blank" rel="noreferrer">{fact.label}</a></p>
          : <SaveFact onSave={note => {
              setFact(factSource(note, note.body));
              setChoice("fact");
              setVerified(undefined);
              void refresh?.();
              setOpen(connected ? "start" : "connect");
            }} />}
        </div>
        <div hidden={choice !== "file"}>
          <Jumpstart onProgress={report} onAttention={showFiles} />
          {readable.length > 1 && <label>File to ask about
            <select value={file?.href} onChange={event => {setSelected(event.target.value); setVerified(undefined);}}>
              {readable.map(item => <option key={item.href} value={item.href}>{item.label}</option>)}
            </select>
          </label>}
          {progress && hasFiles && !file && <p role="status">
            {progress.reading_enabled && batches.some(b => b.files.some(f => f.ref && f.state === "waiting"))
              ? "Reading your file. You can save a fact while you wait."
              : "No readable file yet. Try a text file or save a fact instead."}
          </p>}
        </div>
        <div className="guide-actions">
          {source && <button className="primary" onClick={() => setOpen(connected ? "start" : "connect")}>Continue</button>}
          <button type="button" className="guide-link" onClick={skipFiles}>Skip for now</button>
        </div>
      </Panel>

      <Panel title={TITLES.connect} shown={open === "connect"}>
        <label>Choose your assistant{" "}
          <select value={assistant} onChange={event => chooseAssistant(event.target.value as Assistant)}>
            {assistants.map(name => <option key={name}>{name}</option>)}
          </select>
        </label>
        <p>Use this server address.</p>
        <div className="connect-url">
          <code>{endpoint}</code>
          <CopyButton label="Copy address" copied={copied === "endpoint"} onCopy={() => void copy("endpoint", endpoint)} />
        </div>
        <Instructions assistant={assistant} endpoint={endpoint} />
        <p>Sign in with the same account you used here.</p>
        <p className="muted">Your assistant can reach everything you can. What it reads is sent to whoever runs it. See <a href="/privacy">the privacy page</a>.</p>
        <details className="guide-help">
          <summary>If it does not connect</summary>
          <p>Check that Reef is enabled in the chat. Remove any outdated connection, add the current address and sign in again.</p>
          <button onClick={() => setRetry(n => n + 1)}>Check again</button>
        </details>
        {another && <p>Use the same Reef account in a different assistant, then repeat your question.</p>}
        {tracked && !another && (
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
        {source && <>
          <p>Start a new chat in {assistant}. Paste this question, then come back to check the answer.</p>
          <div className="jumpstart-message">
            <p>{source.question}</p>
            <CopyButton label="Copy question" copied={copied === "question"} onCopy={() => void copy("question", source.question)} />
          </div>
          <details className="guide-help">
            <summary>Compare with the source</summary>
            {source.answer && <blockquote>{source.answer}</blockquote>}
            <a href={source.href} target="_blank" rel="noreferrer">Open original · {source.label}</a>
          </details>
        </>}
        {hasFiles && <details className="guide-help"><summary>Turn files into notes (optional)</summary>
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
        </details>}
        {!source && (
          <>
            <p>Paste this message into a new conversation to check that it worked.</p>
            <div className="jumpstart-message">
              <p>{NO_FILES_MESSAGE}</p>
              <CopyButton label="Copy message" copied={copied === "message"} onCopy={() => void copy("message", NO_FILES_MESSAGE)} />
            </div>
          </>
        )}
        {!source && <p><button className="guide-link" onClick={() => setOpen("files")}>Add a source to get a question you can verify</button></p>}
        {source && status?.feedback === "waiting" && !another && <p role="status">
          Waiting for a search that finds a passage. Ask your assistant to use Reef recall.{" "}
          <button onClick={() => setRetry(n => n + 1)}>Check search again</button>
        </p>}
        {verified === undefined && (source || status?.feedback === "ask") && (status?.feedback !== "waiting" || another) &&
          <RecallFeedback record={status?.feedback === "ask"} onAnswer={yes => {setVerified(yes); setStatus(current => current && {...current, feedback: undefined});}} />}
        {verified === false && <p role="status">Try a new chat with Reef enabled and ask for a direct quote. <button onClick={() => {setVerified(undefined); setRetry(n => n + 1);}}>Try again</button></p>}
        {verified && <div role="status">
          <p>Thanks for the feedback.</p>
          <p>Your answer matches. Try the same question in another assistant.</p>
          <button onClick={tryAnother}>Connect another assistant</button>
        </div>}
        {tracked && !another && verified === undefined && !status?.feedback && (
          <Waiting
            done={started}
            waiting="Waiting for your assistant to open reef. This page updates by itself."
            happened="Your assistant is working with reef."
          />
        )}
        <div className="guide-actions">
          {(allDone || verified) && (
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
            Open your assistant’s settings and find its personal instructions.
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
          Your setup guide is complete.
          What it saves appears under <Link to="/index">Engrams</Link>.
        </p>
        <p className="muted">
          {hasFiles && `${summaryOfAll(batches)}. `}
          To add <span className="reef-name">reef</span> on another device or to
          add files, choose a step above.
        </p>
        <button onClick={tryAnother}>Try another assistant</button>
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
