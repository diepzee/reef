/**
 * Fixed-reason abuse report panel shared by the public `/a` page and the
 * signed-in "Shared with you" page. Carries no free-text input by design.
 */

import { useState, type FormEvent } from "react";

import { REPORT_REASONS, type ReportReason } from "../artifactSvg";

export function ReportArtifact({
  onSubmit,
}: {
  onSubmit: (reason: ReportReason) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<ReportReason>("deception");
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setSending(true);
    setError(null);
    try {
      await onSubmit(reason);
      setSent(true);
      setOpen(false);
    } catch {
      setError("Could not send the report right now.");
    } finally {
      setSending(false);
    }
  }

  if (sent) {
    return <p className="muted report-confirm">Thank you. Your report has been sent.</p>;
  }

  return (
    <div className="report-wrap">
      {!open ? (
        <button type="button" className="report-trigger" onClick={() => setOpen(true)}>
          Report this page
        </button>
      ) : (
        <form className="report-panel" onSubmit={submit}>
          <fieldset className="report-reasons">
            <legend>Why are you reporting this page?</legend>
            {REPORT_REASONS.map((item) => (
              <label key={item.value} className="report-option">
                <input
                  type="radio"
                  name="report-reason"
                  value={item.value}
                  checked={reason === item.value}
                  onChange={() => setReason(item.value)}
                />
                <span>{item.label}</span>
              </label>
            ))}
          </fieldset>
          {error && <div className="notice">{error}</div>}
          <div className="report-actions">
            <button type="submit" disabled={sending}>
              {sending ? "Sending…" : "Send report"}
            </button>
            <button type="button" disabled={sending} onClick={() => setOpen(false)}>
              Cancel
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
