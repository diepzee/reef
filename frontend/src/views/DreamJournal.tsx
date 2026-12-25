/** The visible part of each dream, with an explicit undo choice. */
import { ResourceLink } from "../components/ResourceLink";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiGet, apiSend } from "../api";
import { readTime } from "../relativeTime";

type Action = { action: string; kind: string; space: string; path?: string | null; undone: boolean; undo_note: string | null; can_undo: boolean };
type Dream = { dream: string; at: string; status: string; reason_code?: string | null; spaces: Record<string, Record<string, number>>; actions: Action[]; can_undo: boolean };
type Dreaming = { available: boolean; allowed_spaces: number; owned_spaces: string[] };
const KINDS: Record<string, string> = { create: "Created engram", rewrite: "Rewrote engram", link: "Added link", unlink: "Retired link" };
const NOTES: Record<string, string> = {
  undone: "Undone.", later_change: "Kept a later change.", subject_missing: "The engram or link is no longer here.",
  history_missing: "The earlier revision is no longer here.", merge_still_uses_this: "Undo the merged engram's rewrite first.",
  links_still_use_this: "Links still use this engram. Undo those links first.", already_undone: "Already undone.",
};
const STATUS_LABELS: Record<string, string> = {
  applied: "Applied",
  refused: "Refused",
  shared: "Shared space",
  undone: "Undone",
};

export default function DreamJournal() {
  const [dreams, setDreams] = useState<Dream[] | null>(null);
  const [dreaming, setDreaming] = useState<Dreaming | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [selection, setSelection] = useState<{ dream: string; action?: string } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [offset, setOffset] = useState(0);
  const [nextOffset, setNextOffset] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    apiGet<{ dreams: Dream[]; next_offset?: number | null; dreaming?: Dreaming }>(offset ? `/api/dreams?offset=${offset}` : "/api/dreams").then(
      (data) => { if (active) { setDreams(data.dreams); setDreaming(data.dreaming ?? null); setNextOffset(data.next_offset ?? null); setError(""); } },
      () => { if (active) setError("Your dream journal could not be loaded."); },
    );
    return () => { active = false; };
  }, [attempt, offset]);

  async function undo() {
    if (!selection) return;
    setBusy(true);
    setError("");
    try {
      const result = await apiSend<{ actions: { outcome: string }[] }>("POST", "/api/dreams/undo", selection);
      const undone = result.actions.filter((a) => a.outcome === "undone").length;
      setMessage(`${undone} changes undone. ${result.actions.length - undone} changes kept. The journal explains why.`);
      setSelection(null);
      setAttempt((n) => n + 1);
    } catch { setError("These changes could not be undone. Please try again."); }
    finally { setBusy(false); }
  }

  return <div className="memory-settings">
    <div className="memory-head">
      <h1>Dream journal</h1>
      <p className="muted">See what a dream changed in your spaces. Undo keeps later changes made by anyone.</p>
    </div>
    {error && <div role="alert" className="notice">{error} <button type="button" onClick={() => setAttempt((n) => n + 1)}>Try again</button></div>}
    {message && <p role="status" className="notice ok">{message}</p>}
    {!dreams && !error && <p role="status" className="muted">Loading journal…</p>}
    {dreams?.length === 0 && (
      <div className="empty-card">
        {!dreaming ? (
          <p>No dreams yet.</p>
        ) : !dreaming.available ? (
          <p>No dreams yet. Dreaming is not switched on for Reef yet. There is nothing for you to switch on. This journal fills once it is.</p>
        ) : dreaming.allowed_spaces > 0 ? (
          <p>No dreams yet. A dream runs after a space’s owner uses Reef. It shows here when it finds a plan whose date has passed.</p>
        ) : (
          <>
            <p>No dreams yet. Dreaming only runs in spaces whose owner allows outside AI. The owner does that on the space’s page, under “Outside AI access”.</p>
            {dreaming.owned_spaces.length > 0 ? (
              <p>Spaces you own: {dreaming.owned_spaces.map((space, i) => <span key={space}>
                {i > 0 && ", "}<Link to={`/s/${encodeURIComponent(space)}#outside-ai`}>{space}</Link>
              </span>)}</p>
            ) : (
              <p>You own no space, and only a space’s owner can allow it.</p>
            )}
          </>
        )}
      </div>
    )}
    {(offset > 0 || nextOffset !== null) && (
      <div className="dream-pager">
        {offset > 0 && <button type="button" disabled={busy} onClick={() => { setOffset(0); setSelection(null); }}>Newest dreams</button>}
        {nextOffset !== null && <button type="button" disabled={busy} onClick={() => { setOffset(nextOffset); setSelection(null); }}>Older dreams</button>}
      </div>
    )}
    {selection && <div className="notice" role="group" aria-label="Confirm undo">
      <p>Undo {selection.action ? "this change" : "this dream's changes in spaces you may write"}? Later changes will be kept.</p>
      <div className="ed-toolbar">
        <button type="button" className="primary" disabled={busy} onClick={undo}>Confirm undo</button>
        <button type="button" disabled={busy} onClick={() => setSelection(null)}>Cancel</button>
      </div>
    </div>}
    {dreams?.map((dream) => <section key={dream.dream} className="dream-card">
      <div className="dream-card-head">
        <div className="dream-card-meta">
          <h2>{readTime(dream.at).toLocaleString()}</h2>
          {dream.status && (
            <span className={`dream-status dream-status-${dream.status}`}>
              {STATUS_LABELS[dream.status] ?? dream.status}
            </span>
          )}
        </div>
        {dream.can_undo && <button type="button" disabled={busy} onClick={() => setSelection({ dream: dream.dream })}>Undo dream</button>}
      </div>
      {dream.reason_code && <p className="muted dream-refused">A check refused these changes.</p>}
      {Object.entries(dream.spaces).map(([space, counts]) => <div key={space} className="dream-space">
        <h3>
          <Link to={`/s/${encodeURIComponent(space)}`}>{space}</Link>
        </h3>
        <p>{Object.entries(counts).map(([kind, count]) => `${KINDS[kind] ?? "Change"}: ${count}`).join(" · ")}</p>
        <ul>{dream.actions.filter((a) => a.space === space).map((action) => <li key={action.action}>
          <span className="dream-action-row">
            <span className={`dream-kind ${action.undone ? "dream-kind-undone" : ""}`}>
              {KINDS[action.kind] ?? "Change"}
            </span>
            {action.path ? (
              <ResourceLink
                space={action.space} path={action.path}
                className="dream-action-path"
              >
                {action.path}
              </ResourceLink>
            ) : (
              <span className="muted">engram no longer here</span>
            )}
            {action.undo_note && (
              <span className="muted">{NOTES[action.undo_note] ?? "This change was kept."}</span>
            )}
          </span>
          {action.can_undo && <button type="button" disabled={busy} onClick={() => setSelection({ dream: dream.dream, action: action.action })}>Undo change</button>}
        </li>)}</ul>
      </div>)}
    </section>)}
  </div>;
}
