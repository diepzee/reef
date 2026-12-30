/** Resolve a Home shortcut afresh; reuse the library's existing file preview. */
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { ApiError, apiGet } from "../api";
import type { LibraryFile } from "../libraryFile";
import { useMediaQuery } from "../useMediaQuery";
import { FilePreview } from "./FilePreview";

type Address = Pick<LibraryFile, "space" | "key">;
export function HomeFilePreview({ source, trigger, background, onClose }: {
  source: Address;
  trigger: HTMLElement;
  background: RefObject<HTMLDivElement | null>;
  onClose: () => void;
}) {
  const [file, setFile] = useState<LibraryFile | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const host = useRef<HTMLDivElement>(null);
  const latest = useRef(0);
  const phone = useMediaQuery("(max-width: 700px)");
  const unavailable = useCallback(() => {
    latest.current += 1;
    setFile(null);
    setError("This file is unavailable or you no longer have access.");
  }, []);

  useEffect(() => {
    let active = true;
    function load() {
      if (document.visibilityState === "hidden") return;
      const request = ++latest.current;
      setFile(null); setError("");
      const params = new URLSearchParams({ space: source.space, key: source.key });
      apiGet<LibraryFile>(`/api/files/metadata?${params}`).then(next => {
        if (active && request === latest.current) setFile(next);
      }).catch((problem: unknown) => {
        if (!active || request !== latest.current) return;
        if (problem instanceof ApiError && problem.status === 404) unavailable();
        else setError("Could not load this file. Try again or close the preview to return to Home.");
      });
    }
    load();
    window.addEventListener("focus", load);
    document.addEventListener("visibilitychange", load);
    return () => {
      active = false; latest.current += 1;
      window.removeEventListener("focus", load);
      document.removeEventListener("visibilitychange", load);
    };
  }, [source.space, source.key, attempt, unavailable]);

  // On a phone this is the existing full-width overlay, not a second page.
  useEffect(() => {
    const behind = background.current;
    if (behind) behind.inert = phone;
    return () => { if (behind) behind.inert = false; };
  }, [phone, background]);
  useEffect(() => () => {
    if (background.current) background.current.inert = false;
    if (trigger.isConnected) trigger.focus();
    else background.current?.querySelector<HTMLInputElement>("input[type=search]")?.focus();
  }, [trigger, background]);
  useLayoutEffect(() => {
    if (!host.current?.contains(document.activeElement)) {
      host.current?.querySelector<HTMLButtonElement>('[aria-label="Close preview"]')?.focus();
    }
  }, [file, error]);
  useEffect(() => {
    function escape(event: KeyboardEvent) {
      if (event.key === "Escape" && !event.defaultPrevented) { event.preventDefault(); onClose(); }
    }
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [onClose]);

  return <div ref={host} onKeyDown={event => {
    if (!phone || event.key !== "Tab") return;
    const controls = Array.from(host.current?.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], input, select, textarea, [tabindex="0"]') ?? []);
    const first = controls[0], last = controls.at(-1);
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
  }}>
    {file ? <FilePreview file={file} page={null} onClose={onClose} mayWrite={false}
      onTags={() => {}} onUnavailable={unavailable} /> :
      <aside id="file-preview" className="files-preview" aria-label="File preview">
        <div className="files-preview-head">
          <h2 className="files-preview-name">File preview</h2>
          <button type="button" aria-label="Close preview" onClick={onClose}>✕</button>
        </div>
        <div className="files-preview-body">
          {error ? <><p role="alert">{error}</p><button onClick={() => setAttempt(n => n + 1)}>Try again</button></>
            : <p role="status">Loading file…</p>}
        </div>
      </aside>}
  </div>;
}
