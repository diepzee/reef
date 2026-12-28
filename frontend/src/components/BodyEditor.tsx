/**
 * The text of an engram, edited as it reads.
 *
 * The editor is loaded when somebody edits, not with the app. If that fails,
 * for instance because a new release replaced it while this tab was open,
 * there is a plain text box instead, so nobody is kept from writing.
 */

import { useEffect, useRef, useState, type MouseEvent } from "react";
import { Bold, Heading, Italic, Link as LinkIcon, List, ListChecks } from "lucide-react";

import { onlyWindowsEndings } from "../lineEndings";
import type { EditorAction, LinkOffer, LiveEditor, ReadingPlace } from "../liveEditor";

const TOOLS: ReadonlyArray<{ action: EditorAction; label: string; Icon: typeof Bold }> = [
  { action: "heading", label: "Heading", Icon: Heading },
  { action: "bold", label: "Bold", Icon: Bold },
  { action: "italic", label: "Italic", Icon: Italic },
  { action: "list", label: "List", Icon: List },
  { action: "checklist", label: "Checklist", Icon: ListChecks },
  { action: "link", label: "Link to an engram", Icon: LinkIcon },
];

/** The buttons for the text; without an editor they have nothing to do. */
export function BodyTools({ editor }: { editor: LiveEditor | null }) {
  return (
    <div className="ed-tools" role="group" aria-label="Formatting">
      {TOOLS.map(({ action, label, Icon }) => (
        <button
          key={action}
          type="button"
          className="icon-button"
          aria-label={label}
          title={label}
          disabled={!editor}
          // The text keeps its cursor, and a phone its keyboard.
          onMouseDown={(event: MouseEvent) => event.preventDefault()}
          onClick={() => editor?.run(action)}
        >
          <Icon size={16} aria-hidden="true" />
        </button>
      ))}
    </div>
  );
}

export function BodyEditor({ space, body, offers, place, describedBy, onChange, onReady }: {
  space: string;
  /** What the editor starts with; after that it keeps the text itself. */
  body: string;
  /** The engrams a link can point to. */
  offers: LinkOffer[];
  /** Where the reader was on the reading page. */
  place?: ReadingPlace;
  describedBy?: string;
  onChange: (body: string) => void;
  onReady: (editor: LiveEditor | null) => void;
}) {
  const holder = useRef<HTMLDivElement>(null);
  const plain = useRef<HTMLTextAreaElement>(null);
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  // The editor lives longer than one render, and asks for the latest of these.
  const [windowsEndings] = useState(() => onlyWindowsEndings(body));
  const latest = useRef({ offers, onChange });
  latest.current = { offers, onChange };

  useEffect(() => {
    let active = true;
    let editor: LiveEditor | null = null;
    import("../liveEditor")
      .then(({ createLiveEditor }) => {
        if (!active || !holder.current) return;
        editor = createLiveEditor({
          parent: holder.current,
          body,
          space,
          label: "Body",
          describedBy,
          offers: () => latest.current.offers,
          covered: () => document.querySelector(".ed-tools")?.getBoundingClientRect().bottom ?? 0,
          onChange: (text) => latest.current.onChange(text),
        });
        setState("ready");
        onReady(editor);
        if (place) editor.goTo(place);
      })
      .catch(() => {
        if (!active) return;
        editor?.view.destroy();
        onReady(null);
        setState("failed");
      });
    return () => {
      active = false;
      editor?.view.destroy();
      onReady(null);
    };
    // Once: from here on the editor has the text.
  }, []);

  useEffect(() => {
    const box = plain.current;
    if (!box) return;
    box.style.height = "auto";
    box.style.height = `${box.scrollHeight}px`;
  }, [state, body]);

  return (
    <>
      {state === "loading" && <p role="status" className="muted">Loading the editor…</p>}
      {state === "failed" && (
        <>
          <p className="muted">The editor could not be loaded. You can edit the Markdown here.</p>
          <textarea
            ref={plain}
            aria-label="Body"
            aria-describedby={describedBy}
            className="ed-input editor-textarea"
            value={body}
            // A text box gives every line ending back as `\n`.
            onChange={({ target: { value } }) => onChange(windowsEndings ? value.replaceAll("\n", "\r\n") : value)}
          />
        </>
      )}
      <div ref={holder} className="page-body live-editor" />
    </>
  );
}
