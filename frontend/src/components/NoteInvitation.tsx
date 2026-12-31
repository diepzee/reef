import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, apiGet, apiSend } from "../api";
import { InvitePass } from "./InvitePass";
import "./noteInvitation.css";

export type NoteAddress = { space: string; path: string };
type Preview = {
  token: string; text: string; effect: string; recipient: string; destination: string;
  path: string; access: string; original_moves: boolean;
  members: { name: string; email: string }[];
};
type Receipt = { link: string; message: string; email: string };

export function NoteInvitation({ note }: { note: NoteAddress }) {
  const [open, setOpen] = useState(false);
  return <section className="note-invite">
    {!open ? <button type="button" onClick={() => setOpen(true)}>Invite a colleague from this note</button>
      : <InvitationForm key={`${note.space}/${note.path}`} note={note} close={() => setOpen(false)} />}
  </section>;
}

function InvitationForm({ note, close }: { note: NoteAddress; close: () => void }) {
  const [spaces, setSpaces] = useState<string[]>();
  const [destination, setDestination] = useState(note.space === "personal" ? "" : note.space);
  const [email, setEmail] = useState("");
  const [mode, setMode] = useState("whole");
  const [section, setSection] = useState("");
  const [path, setPath] = useState(note.path);
  const [preview, setPreview] = useState<Preview>();
  const [receipt, setReceipt] = useState<Receipt>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    apiGet<{ spaces: string[] }>("/api/note-invitations/options").then(result => {
      if (!active) return;
      const available = result.spaces.filter(space => note.space === "personal" || space === note.space);
      setSpaces(available);
      setDestination(current => current || available[0] || "");
    }).catch(() => { if (active) setError("Couldn’t load your shared spaces. Close this form and try again."); });
    return () => { active = false; };
  }, [note.space]);
  const values = { ...note, destination, email, ...(mode === "passage" ? { section, to_path: path } : {}) };
  async function submit(confirm?: string) {
    setBusy(true); setError("");
    try {
      const result = await apiSend<Preview | Receipt>("POST", "/api/note-invitations", { ...values, ...(confirm ? { confirm } : {}) });
      if (confirm) setReceipt(result as Receipt); else setPreview(result as Preview);
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.detail || problem.message : "Couldn’t confirm the invitation. Try again with the same confirmation, or check the space before starting again.");
    } finally { setBusy(false); }
  }
  return <div role="region" aria-label="Invite from this note">
    <h2>Invite from this note</h2>
    {receipt ? <>
      <p role="status">Access is ready for {receipt.email}. Pass the link on yourself.</p>
      <InvitePass link={receipt.link} message={receipt.message} />
      {!receipt.link && <p>The site address is not configured. Ask your Reef operator for the invitation link.</p>}
      <button onClick={close}>Done</button>
    </> : preview ? <>
      <h3>Review before sharing</h3>
      <p><strong>Recipient:</strong> {preview.recipient}</p>
      <p><strong>Destination:</strong> {preview.destination}/{preview.path}</p>
      <p><strong>Current members:</strong> {preview.members.map(member => member.email || member.name).join(", ")}</p>
      <p>{preview.effect}</p>
      <p className="disclosure">{preview.access}</p>
      <h3>Exact text to share</h3>
      <pre className="note-invite-text">{preview.text}</pre>
      <p>No note text or title goes into the invitation message. Reef sends no email.</p>
      <button className="primary" disabled={busy} onClick={() => void submit(preview.token)}>{busy ? "Confirming…" : "Confirm sharing and invitation"}</button>{" "}
      <button disabled={busy} onClick={() => setPreview(undefined)}>Change choices</button>{" "}
      <button disabled={busy} onClick={close}>Cancel</button>
    </> : <form onSubmit={event => { event.preventDefault(); void submit(); }}>
      <p>Source: {note.space}/{note.path}</p>
      {spaces?.length === 0 ? (note.space === "personal" ? <p>You need a shared space you own. <Link to="/spaces/new">Create a shared space</Link>, then return to this note. Creating a space is a separate action.</p> : <p>Only this shared space’s owner can invite another member. Ask the owner to share the invitation.</p>) : <>
        <label>Destination shared space<select required value={destination} onChange={event => setDestination(event.target.value)} disabled={busy}>
          <option value="">Choose a space</option>{spaces?.map(space => <option key={space}>{space}</option>)}
        </select></label>
        <label>Recipient email<input type="email" required maxLength={255} value={email} onChange={event => setEmail(event.target.value)} disabled={busy} /></label>
        {note.space === "personal" && <>
          <label>Material to share<select value={mode} onChange={event => setMode(event.target.value)} disabled={busy}>
            <option value="whole">Whole note</option><option value="passage">One exact passage</option>
          </select></label>
          {mode === "passage" && <>
            <label>Exact passage from the source<textarea required value={section} onChange={event => setSection(event.target.value)} disabled={busy} /></label>
            <label>New shared note path<input required value={path} onChange={event => setPath(event.target.value)} disabled={busy} /></label>
          </>}
        </>}
        <p>Next, review the exact text, who can read it and what happens to your original. No access is granted before confirmation.</p>
        <button className="primary" disabled={busy || !spaces?.length}>{busy ? "Preparing…" : "Review sharing"}</button>{" "}
      </>}
      <button type="button" disabled={busy} onClick={close}>Cancel</button>
    </form>}
    {error && <p role="alert">{error}</p>}
  </div>;
}
