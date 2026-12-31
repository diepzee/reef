/** Explicit copy of a fixed public example. Rendering and sign-in never write. */
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, apiGet, apiSend } from "../api";
import { ArtifactPreview } from "../components/ArtifactPreview";
import { useMe } from "../useMe";
import { useIndex } from "../IndexProvider";
import Connect from "./Connect";
import type { Source } from "./FirstMemory";
import "./TripExample.css";

type Copy = { path: string; title: string; body: string };
type Preview = { revision: string; title: string; body: string; question: string; copyable: boolean; copy: Copy | null };

export default function TripExample() {
  const { me } = useMe();
  const { refresh } = useIndex();
  return <TripCopy key={me?.person_id} account={me?.person_id ?? ""} refresh={refresh} />;
}

export function TripCopy({ account, refresh }: { account: string; refresh?: () => Promise<void> }) {
  const [preview, setPreview] = useState<Preview>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [connect, setConnect] = useState(false);
  const inFlight = useRef(false);
  useEffect(() => {
    let active = true;
    setLoading(true); setError(""); setPreview(undefined);
    apiGet<Preview>("/api/examples/trip").then(data => {
      if (active) setPreview(data);
    }).catch(problem => {
      if (active) setError(problem instanceof ApiError && problem.status === 410
        ? "This example is no longer available. Any copy you already saved remains in Personal."
        : "Couldn’t load the example. Nothing has been copied by opening this page.");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [attempt]);

  async function confirm() {
    if (!preview?.copyable || preview.copy || inFlight.current) return;
    inFlight.current = true; setSaving(true); setError("");
    try {
      const result = await apiSend<{ copy: Copy }>("POST", "/api/examples/trip/copy", { revision: preview.revision, confirm: true });
      setPreview(current => current && { ...current, copy: result.copy });
      void refresh?.();
    } catch (problem) {
      if (problem instanceof ApiError && [403, 409, 410].includes(problem.status)) {
        setPreview(undefined);
        setError("The example changed or copying is no longer available. Reload the preview before deciding again.");
      } else setError("Couldn’t confirm the copy. Try again to check the same copy; a retry will not duplicate or overwrite it.");
    } finally { inFlight.current = false; setSaving(false); }
  }

  const copy = preview?.copy;
  const href = copy ? "/s/personal/engram/" + encodeURIComponent(copy.path) : "";
  if (connect && copy && preview) {
    const source: Source = { label: copy.title, href: "/app" + href,
      note: { space: "personal", path: copy.path },
      question: `Use Reef recall in my personal space. ${preview.question} Check personal/${copy.path}, quote the passage and cite the note. If you cannot find it, say so.` };
    return <Connect account={account} initial={source} entry="example-trip" refresh={refresh} />;
  }
  return <section className="trip-copy">
    <h1>{copy ? "Your private trip copy" : "Preview your private copy"}</h1>
    {loading && <p role="status">Loading example…</p>}
    {error && <p role="alert">{error}</p>}
    {!loading && !preview && <p><button onClick={() => setAttempt(n => n + 1)}>Reload preview</button>{" · "}<Link to="/">Open Personal from Home</Link></p>}
    {preview && <>
      <p>{copy ? "This copy belongs to you in Personal. Your changes never update the public example." : "Save the plan and the included invented source as one note in Personal. Only you and assistants you connect can read it unless you deliberately share it later."}</p>
      <p className="muted">Synthetic example, not travel advice. No people, permissions, bookings or private links are copied. Removing the public example will not delete your confirmed copy.</p>
      <h2>{copy?.title ?? preview.title}</h2>
      <ArtifactPreview kind="markdown" source={copy?.body ?? preview.body} title={copy?.title ?? preview.title} description="Synthetic trip and included source" space="personal" viewOrigin={null} />
      <div className="guide-actions trip-copy-actions">
        {copy ? <>
          <Link className="button" to={href}>Open or edit your copy</Link>
          <button type="button" onClick={() => setConnect(true)}>Check with an assistant (optional)</button>
        </> : <>
          {preview.copyable ? <button className="primary" disabled={saving} onClick={() => void confirm()}>{saving ? "Creating private copy…" : "Create private copy in Personal"}</button>
            : <p role="status">Copying is disabled. You can still read the public example.</p>}
          {!saving && <a href="/examples/trip">Cancel — return to the example</a>}
        </>}
      </div>
      {copy && <p className="muted">Use the note’s usual controls to edit or delete it, or export it with your account. No assistant connection is needed to keep using it.</p>}
    </>}
  </section>;
}
