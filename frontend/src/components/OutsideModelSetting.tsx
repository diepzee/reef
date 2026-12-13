/** The space owner's consent for text to leave Reef during background work. */
import { useEffect, useRef, useState } from "react";
import { apiGet, apiSend } from "../api";

type Settings = { allow_outside_model: boolean; is_owner: boolean };

export function OutsideModelSetting({ alias }: { alias: string }) {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const path = `/api/spaces/${encodeURIComponent(alias)}/settings`;
  const section = useRef<HTMLElement>(null);
  // The dream journal links here; the router does not scroll to an anchor itself.
  useEffect(() => {
    if (window.location.hash === "#outside-ai") section.current?.scrollIntoView?.();
  }, []);
  useEffect(() => {
    let active = true;
    setSettings(null);
    setError("");
    apiGet<Settings>(path).then(value => { if (active) setSettings(value); })
      .catch(() => { if (active) setError("Could not load outside AI access."); });
    return () => { active = false; };
  }, [path]);

  async function change(allow: boolean) {
    setSaving(true);
    setError("");
    try {
      setSettings(await apiSend<Settings>("PUT", path, { allow_outside_model: allow }));
    } catch {
      setError("Could not save outside AI access. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return <section id="outside-ai" ref={section} className="outside-ai" aria-label="Outside AI access">
    <div className="section-label">Outside AI access</div>
    <label title="When dreaming runs, the whole engram, its title and path, and short passages from related engrams in this space go to Google (Gemini API), using the paid tier. Processing is global, including the United States, and is not restricted to the EU. Only the space’s owner can allow this.">
      <input type="checkbox" checked={settings?.allow_outside_model ?? false}
        disabled={!settings?.is_owner || saving}
        onChange={event => void change(event.target.checked)} /> Allow outside AI
    </label>
    <p className="muted">When dreaming runs, the whole engram, its title and path, and short passages from related engrams in this space go to Google (Gemini API), using the paid tier. Processing is global, including the United States, and is not restricted to the EU. Google does not use this paid-tier content to improve its products.
      {!settings?.is_owner && settings && " Only the space’s owner can change this."}
      {" "}<a href="https://reefwith.me/privacy">Privacy details</a>
    </p>
    {error && <p role="alert" className="notice">{error}</p>}
  </section>;
}
