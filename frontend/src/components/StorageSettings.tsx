/** The signed-in owner's storage, including their shared spaces. */
import { useEffect, useState } from "react";
import { apiGet } from "../api";

type Storage = { used_bytes: number; limit_bytes: number; remaining_bytes: number };
const gb = (bytes: number) => new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(bytes / 1_000_000_000);

export default function StorageSettings() {
  const [storage, setStorage] = useState<Storage | null>(null);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    apiGet<Storage>("/api/me/storage").then(
      (data) => { if (active) { setStorage(data); setError(false); } },
      () => { if (active) setError(true); },
    );
    return () => { active = false; };
  }, [attempt]);
  return <section className="storage-settings" aria-labelledby="storage-title">
    <h2 id="storage-title">Storage</h2>
    {storage ? <>
      <p className="storage-total"><strong>{gb(storage.used_bytes)} GB</strong> of {gb(storage.limit_bytes)} GB used</p>
      <meter className="storage-meter" aria-label="Account storage used" min={0} max={Math.max(1, storage.limit_bytes)} value={Math.min(storage.used_bytes, storage.limit_bytes)} />
      {storage.remaining_bytes === 0 && <p className="notice">Your storage is full. Delete files or other content to make room. You can still open and download everything you keep.</p>}
    </> : error ? <p className="notice" role="alert">Storage usage could not be loaded. <button type="button" onClick={() => { setError(false); setAttempt((n) => n + 1); }}>Retry storage</button></p>
      : <p className="muted">Loading storage usage…</p>}
    <p className="muted">Files, engrams and artifacts in spaces you own count once, including shared spaces. Content in someone else’s space counts towards their allowance.</p>
    <p className="muted">Old versions, backups and search indexes do not count. Uploads reserve space while they arrive.</p>
  </section>;
}
