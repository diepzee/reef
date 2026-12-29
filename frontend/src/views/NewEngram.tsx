/**
 * "Create a new engram": a path form, then the shared editor in create mode.
 *
 * The path is chosen up front and fixed for the rest of the flow — the
 * editor that follows has no way to rename an engram, only to save its body.
 */

import { useState, type ReactNode } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { normalizeEngramPath, engramPathProblem } from "../engramPath";
import { useWriteSpace, WriteSpace } from "../components/WriteSpace";
import { folderHref, useFolders } from "../useFolders";
import { EngramEditor } from "./Editor";

export default function NewEngram() {
  const { space = "" } = useParams<{ space: string }>();
  const folder = useSearchParams()[0].get("folder") || undefined;
  return space ? <InSpace key={`${space}/${folder ?? ""}`} space={space} folder={folder} /> : <FromHome />;
}

function InSpace({ space, folder }: { space: string; folder?: string }) {
  const { spaces, failed, maxFileBytes } = useFolders();
  const home = spaces.find((entry) => entry.space === space);
  const selected = home?.folders.find((entry) => entry.id === folder);
  let destination: ReactNode;
  if (folder && failed) destination = <p role="alert">Could not load this folder. Reload the page to try again.</p>;
  else if (folder && !home && maxFileBytes === null) destination = <p role="status">Loading this folder…</p>;
  else if (folder && (!selected || !home?.writable)) destination = <p role="alert">This folder is no longer available for adding things. <Link to={folderHref(space, "")}>Open {space}</Link> to choose another.</p>;
  else if (selected) destination = <p>Folder: <strong>{selected.path}</strong></p>;
  const available = !folder || (!failed && selected && home?.writable);
  // Keep the form mounted: a reload or removed folder must not erase a draft.
  return <Form space={available ? space : ""} folder={folder} destination={destination} />;
}

function FromHome() {
  const destination = useWriteSpace();
  return (
    <Form
      space={destination.available ? destination.space : ""}
      folder={destination.folder?.id}
      destination={<WriteSpace {...destination} />}
    />
  );
}

function Form({ space, folder, destination }: { space: string; folder?: string; destination?: ReactNode }) {
  const [path, setPath] = useState("");
  const [confirmed, setConfirmed] = useState<{ path: string; space: string; folder?: string } | null>(null);

  // Both derived from what is in the box right now, so the form answers
  // while they type rather than waiting for a rejected submit.
  const normalized = normalizeEngramPath(path);
  const problem = engramPathProblem(normalized);
  const fixed = normalized !== "" && normalized !== path.trim();

  function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!space || !normalized || problem) return;
    setConfirmed({ path: normalized, space, folder });
  }

  if (confirmed) {
    return (
      <EngramEditor
        space={confirmed.space}
        path={confirmed.path}
        mode="create"
        initialTitle=""
        initialTags={[]}
        initialBody=""
        initialVersion={0}
        initialFolder={confirmed.folder}
      />
    );
  }

  return (
    <div>
      <div className="ed-head">
        <h1>New engram</h1>
        {space && <span className="ed-head-path">{space}</span>}
      </div>
      <form onSubmit={handleSubmit}>
        {destination}
        <div className="ed-field">
          <label htmlFor="new-page-path" className="ed-label">
            Path
          </label>
          <input
            id="new-page-path"
            className="ed-input"
            value={path}
            onChange={(event) => setPath(event.target.value)}
            aria-invalid={problem ? true : undefined}
            aria-describedby="new-page-path-hint"
            autoComplete="off"
            autoCapitalize="off"
            spellCheck={false}
            required
          />
        </div>
        <p className="muted ed-note" id="new-page-path-hint" aria-live="polite">
          {problem ? (
            <span className="ed-problem">{problem}</span>
          ) : fixed ? (
            <>
              Will be created as <code>{normalized}</code>.
            </>
          ) : (
            <>
              Something like <code>trip/packing-list</code> — “.md” is added
              for you, and “meta/” is reserved.
            </>
          )}
        </p>
        <div className="ed-toolbar">
          <button
            type="submit"
            className="ed-save"
            disabled={!space || !normalized || problem !== null}
          >
            Continue
          </button>
        </div>
      </form>
    </div>
  );
}
