/**
 * What an inviter passes on: a ready-made message, and the link inside it.
 *
 * reef sends no invitation email, so an invitation reaches nobody until the
 * inviter sends it themselves. This puts the words in their hands — shown
 * in full, so they can read what they are about to send, with one button to
 * copy the message and one for the bare link.
 *
 * The link is an ordinary app address. It holds no secret: whoever opens it
 * still signs in, and only the invited address gets anything. That is why it
 * can be shown and copied freely here.
 */

import { useState } from "react";

/** Props for {@link InvitePass}. */
interface InvitePassProps {
  /** The invitation link; empty when the server could not build one. */
  link: string;
  /** The plain-text message around the link. */
  message: string;
}

export function InvitePass({ link, message }: InvitePassProps) {
  const [copied, setCopied] = useState<"message" | "link" | null>(null);

  if (!link) return null;

  async function copy(what: "message" | "link") {
    try {
      await navigator.clipboard.writeText(what === "message" ? message : link);
      setCopied(what);
      window.setTimeout(() => setCopied(null), 2000);
    } catch {
      // Clipboard access is refused in some browsers and on insecure
      // origins. The message is on screen and selectable either way, so
      // the only wrong outcome is claiming success.
      setCopied(null);
    }
  }

  return (
    <div className="invite-pass">
      <div className="invite-pass-label">
        Send this yourself — <span className="reef-name">reef</span> sends no email
      </div>
      <p className="invite-pass-message">{message}</p>
      <div className="invite-pass-actions">
        <button type="button" className="primary" onClick={() => copy("message")}>
          {copied === "message" ? "Copied" : "Copy message"}
        </button>
        <button type="button" onClick={() => copy("link")}>
          {copied === "link" ? "Copied" : "Copy link only"}
        </button>
      </div>
    </div>
  );
}
