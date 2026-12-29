/** Account controls and revocable browser sign-ins. */
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { apiGet, apiSend } from "../api";
import StorageSettings from "../components/StorageSettings";

type Device = {
  id: string;
  label: string;
  current: boolean;
  remembered: boolean;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
};
type Result = { devices: Device[]; signed_out?: boolean; logout_url?: string };
type Confirmation = { id: string; label: string } | "all" | "forget";

function date(value: string) {
  return new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export default function Settings() {
  const [devices, setDevices] = useState<Device[] | null>(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const previousFocus = useRef<HTMLElement | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const current = devices?.find((device) => device.current);

  useEffect(() => {
    let active = true;
    apiGet<Result>("/api/me/devices").then(
      (data) => { if (active) { setDevices(data.devices); setError(""); } },
      () => { if (active) setError("Your devices could not be loaded. Try again."); },
    );
    return () => { active = false; };
  }, [attempt]);

  useEffect(() => { if (confirmation) cancel.current?.focus(); }, [confirmation]);

  function confirm(choice: Confirmation, trigger: HTMLElement) {
    previousFocus.current = trigger;
    setError("");
    setStatus("");
    setConfirmation(choice);
  }

  function dismiss() {
    setConfirmation(null);
    requestAnimationFrame(() => previousFocus.current?.focus());
  }

  function endSession(result: { signed_out?: boolean; logout_url?: string }) {
    if (!result.signed_out) return false;
    window.location.href = result.logout_url ?? "/app/signed-out";
    return true;
  }

  async function remember(remembered: boolean) {
    setBusy(true);
    setError("");
    setStatus("");
    try {
      const result = await apiSend<Result>("PATCH", "/api/me/devices/current", { remembered });
      if (endSession(result)) return;
      setDevices(result.devices);
      setConfirmation(null);
      setStatus(remembered ? "This device is now remembered." : "This device now uses the usual sign-in limits.");
      requestAnimationFrame(() => previousFocus.current?.focus());
    } catch {
      setError("Your choice could not be saved. Try again.");
    } finally { setBusy(false); }
  }

  async function revoke() {
    if (!confirmation) return;
    if (confirmation === "forget") { await remember(false); return; }
    setBusy(true);
    setError("");
    try {
      const path = confirmation === "all" ? "/api/me/devices" : `/api/me/devices/${confirmation.id}`;
      const result = await apiSend<{ signed_out: boolean; logout_url?: string }>("DELETE", path);
      if (endSession(result)) return;
      if (confirmation !== "all") {
        setDevices((rows) => rows?.filter((row) => row.id !== confirmation.id) ?? null);
        setStatus(`${confirmation.label} was signed out of Reef.`);
      }
      setConfirmation(null);
      heading.current?.focus();
    } catch {
      setError("Access could not be revoked. Try again; the device may still be signed in.");
    } finally { setBusy(false); }
  }

  const confirmationTitle = confirmation === "all" ? "Sign out every browser?"
    : confirmation === "forget" ? "Stop remembering this device?"
    : confirmation ? `Sign out ${confirmation.label}?` : "";
  const confirmationDetail = confirmation === "all"
    ? "This signs you out of Reef in every browser and installed app, including this one. Your assistant connections stay connected."
    : confirmation === "forget"
      ? "The usual 7-day inactivity and 30-day sign-in limits apply again. If you signed in more than 30 days ago, this signs you out now."
      : "This ends that browser’s access to Reef. It will need to sign in again. Your files and engrams stay in Reef.";

  return (
    <div className="device-settings">
      <div className="memory-head"><h1>Settings</h1></div>
      <nav className="settings-links" aria-label="Account settings">
        <Link to="/profile">Profile</Link><Link to="/memory">Memory</Link>
        <Link to="/connect">Assistants</Link><Link to="/export">Export your data</Link>
      </nav>
      <StorageSettings />
      <section aria-labelledby="devices-title">
        <h2 id="devices-title" tabIndex={-1} ref={heading}>Device access</h2>
        <p className="muted">Each browser or installed app has its own sign-in. Remember the ones you trust, and sign out any you no longer use.</p>
        {error && <p className="notice" role="alert">{error}</p>}
        {!devices ? (
          error ? <button type="button" onClick={() => { setError(""); setAttempt((n) => n + 1); }}>Try again</button>
            : <p className="muted" role="status">Loading your devices…</p>
        ) : (
          <>
            {current && <div className="memory-controls">
              <div className="memory-control">
                <div>
                  <label className="memory-title" htmlFor="remember-device">Remember this device</label>
                  <p className="muted" id="remember-detail">Stay signed in for up to a year, unless you leave Reef unused for 90 days. Only turn this on for a device you trust.</p>
                  <p className="muted">When off: 7 days without activity, or 30 days from sign-in.</p>
                </div>
                <input id="remember-device" type="checkbox" role="switch" className="memory-switch" checked={current.remembered}
                  disabled={busy || confirmation !== null} aria-describedby="remember-detail"
                  onChange={(event) => event.target.checked ? remember(true) : confirm("forget", event.currentTarget)} />
              </div>
            </div>}
            <h3>Signed-in browsers</h3>
            {devices.length === 0 && <p className="muted">No active browsers were found. <button type="button" onClick={() => setAttempt((n) => n + 1)}>Refresh</button></p>}
            <ul className="device-list">
              {[...devices].sort((a, b) => Number(b.current) - Number(a.current)).map((device) => (
                <li key={device.id}>
                  <div className="device-details">
                    <div className="device-name">{device.label}{device.current && <span className="device-current">This device</span>}</div>
                    <p className="muted">{device.remembered ? "Remembered" : "Usual sign-in limits"} · {device.current ? "Active now" : `Last used ${date(device.last_seen_at)}`}</p>
                    <p className="muted">Signed in {date(device.created_at)}</p>
                  </div>
                  <button type="button" disabled={busy || confirmation !== null} aria-label={`Sign out ${device.label}${device.current ? " (this device)" : ""}`} onClick={(event) => confirm({ id: device.id, label: device.label }, event.currentTarget)}>Sign out</button>
                </li>
              ))}
            </ul>
            <p className="device-legacy-note muted">Browsers signed in before this feature appear when they next use Reef. “Sign out everywhere” includes those browsers too.</p>
            {confirmation && <div className="device-confirm" role="region" aria-labelledby="confirm-device-title" onKeyDown={(event) => { if (event.key === "Escape" && !busy) dismiss(); }}>
              <h3 id="confirm-device-title">{confirmationTitle}</h3>
              <p>{confirmationDetail}</p>
              <div className="device-confirm-actions">
                <button type="button" ref={cancel} disabled={busy} onClick={dismiss}>Cancel</button>
                <button type="button" className="danger" disabled={busy} onClick={revoke}>{busy ? "Saving…" : confirmation === "forget" ? "Stop remembering" : "Confirm sign out"}</button>
              </div>
            </div>}
            <div className="device-all">
              <div><h3>Sign out everywhere</h3><p className="muted">End all browser and PWA sign-ins, including this one.</p></div>
              <button type="button" disabled={busy || confirmation !== null} onClick={(event) => confirm("all", event.currentTarget)}>Sign out everywhere</button>
            </div>
            <p role="status" className="device-status muted">{status || (busy ? "Saving…" : "")}</p>
          </>
        )}
      </section>
    </div>
  );
}
