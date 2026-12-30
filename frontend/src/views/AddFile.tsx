/**
 * Where the link leads that an assistant gives when it cannot send a file on
 * itself. The assistant filled in the details; the person chooses the file.
 *
 * The details stand after the `#`, so no server sees them. Signing in on the
 * way drops that part of the address, so they wait in this tab's storage.
 */

import { useEffect, useMemo, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";

import { useAddFiles, type Place } from "../components/AddFiles";
import { useWriteSpace, WriteSpace } from "../components/WriteSpace";
import { useIndex } from "../IndexProvider";
import { folderHref, useFolders } from "../useFolders";
import { entryPath, readEntry } from "../activationEntry";

const WAITING = "reef.addFile";

/** Read the details from the address, or those kept while signing in. */
function detailsFrom(hash: string): string {
  try {
    if (hash.length > 1) window.sessionStorage.setItem(WAITING, hash.slice(1));
    return window.sessionStorage.getItem(WAITING) ?? "";
  } catch {
    // Storage is unavailable; the address still has them unless one signed in.
    return hash.slice(1);
  }
}

export default function AddFile() {
  const { hash } = useLocation();
  const details = useMemo(() => detailsFrom(hash), [hash]);
  // An old link must not fill in the form at a later visit.
  useEffect(() => () => {
    try {
      window.sessionStorage.removeItem(WAITING);
    } catch {
      // Nothing was kept either.
    }
  }, []);
  // Another link is another form.
  return details ? <Form key={details} details={new URLSearchParams(details)} /> : <FromHome />;
}

/** The same upload panel, with a destination chosen by the person. */
function FromHome() {
  const entry = readEntry(useLocation().search);
  const destination = useWriteSpace();
  const adding = useAddFiles({ space: destination.space, folder: destination.folder?.path, folderId: destination.folder?.id }, destination.available);
  return (
    <div className="add-file">
      <h1>Add files</h1>
      <p>Keep documents, photos and other files in Reef.</p>
      {entry === "guide-pdf" && <p>Add a file to Personal to check your first answer. Choose a shared space only if its members should see it.</p>}
      <WriteSpace {...destination} disabled={adding.busy} />
      {destination.available && !adding.busy && (
        <button type="button" className="primary" onClick={adding.choose}>Choose files</button>
      )}
      {adding.panel}
      {entry === "guide-pdf" && <p><Link to={entryPath(entry, "/connect")}>
        {adding.done && destination.space === "personal" ? "Ask about your file" : "Use an existing file or save a fact instead"}
      </Link></p>}
      {adding.done && (
        <p className="add-file-next">
          <Link to={folderHref(destination.space, destination.folder?.id ?? "")}>Open {destination.space}</Link> or <Link to="/">back to Home</Link>.
        </p>
      )}
    </div>
  );
}

function Form({ details }: { details: URLSearchParams }) {
  const place: Place = {
    space: details.get("space") ?? "",
    folder: details.get("folder") || undefined,
    engram: details.get("engram") || undefined,
    description: details.get("description") ?? "",
    tags: details.getAll("tag"),
  };
  const { index } = useIndex();
  const { spaces, failed } = useFolders();
  const home = spaces.find((entry) => entry.space === place.space);
  const adding = useAddFiles(place, home?.writable ?? false);

  let body: ReactNode;
  if (!place.space) {
    body = <p>This link is not complete. Ask your assistant for a new one, or open a space and choose New, then Files.</p>;
  } else if (index && !index.spaces.some((entry) => entry.alias === place.space)) {
    body = <p>You have no space called {place.space}. Ask your assistant to use another one.</p>;
  } else if (home && !home.writable) {
    body = <p>You can read {place.space}, but not add to it. Ask your assistant to use another space.</p>;
  } else if (failed) {
    body = <p>Could not load your spaces. Reload the page to try again.</p>;
  } else if (home && !adding.busy) {
    const facts = [
      ["Space", place.space],
      ["Folder", place.folder],
      ["Belongs to", place.engram],
      ["Tags", place.tags?.join(", ")],
      ["Description", place.description],
    ].filter((fact): fact is [string, string] => Boolean(fact[1]));
    body = (
      <>
        <p>Choose the file your assistant asked for. You can still change the description after that.</p>
        <dl className="add-file-facts">
          {facts.map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        <button type="button" className="primary" onClick={adding.choose}>
          Choose file
        </button>
      </>
    );
  }

  return (
    <div className="add-file">
      <h1>Add a file</h1>
      {body}
      {adding.panel}
      {adding.done && (
        <p className="add-file-next">
          Go back to your assistant and say that the file is there, or{" "}
          <Link to={folderHref(place.space, "")}>open {place.space}</Link>.
        </p>
      )}
    </div>
  );
}
