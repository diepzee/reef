/** Folder containment, with disclosure separate from opening a focused folder page. */
import { useContext, useId, useState, type DragEvent } from "react";
import { Link } from "react-router-dom";
import { Expansion } from "./FolderState";
import { announceFoldersChanged, folderHref, type FileFolder, type FolderSpace } from "../useFolders";
import { dropped, moveTo } from "../moves";
import type { ItemSort } from "../useItems";
import { ItemList } from "./ItemList";

/** The same move operation for a folder row and the unfiled destination. */
function useFolderDrop(writable: boolean, destination: string | null) {
  const [over, setOver] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [moving, setMoving] = useState(false);
  return {
    over,
    feedback: <>{moving && <p role="status" className="muted">Moving…</p>}
      {problem && <p role="alert" className="notice">{problem}</p>}</>,
    events: writable && !moving ? {
      onDragOver: (event: DragEvent) => { event.preventDefault(); setOver(true); },
      onDragLeave: () => setOver(false),
      onDrop: (event: DragEvent) => {
        event.preventDefault(); event.stopPropagation(); setOver(false);
        const content = dropped(event);
        if (!content) return;
        setMoving(true); setProblem(null);
        moveTo(destination, content).catch((error: unknown) => setProblem(error instanceof Error ? error.message : "Could not move this."))
          .finally(() => { setMoving(false); announceFoldersChanged(); });
      },
    } : {},
  };
}

export function UnfiledHeading({ home }: { home: FolderSpace }) {
  const drop = useFolderDrop(home.writable, null);
  return <>
    <h2 className={`loose-items-heading${drop.over ? " folder-row-over" : ""}`} {...drop.events}>
      <Link to={folderHref(home.space, "unsorted")}>Not in a folder</Link>
    </h2>
    {drop.feedback}
  </>;
}

function FolderBranch({ entry, home, sort }: { entry: FileFolder; home: FolderSpace; sort: ItemSort }) {
  const { opened, toggle } = useContext(Expansion);
  const expanded = opened.has(entry.id);
  const region = useId();
  const drop = useFolderDrop(home.writable, entry.id);
  const count = entry.total_file_count + entry.total_artifact_count + (entry.total_engram_count ?? 0);
  return <li className="folder-branch">
    <div className={`folder-row${drop.over ? " folder-row-over" : ""}`} {...drop.events}>
      <button type="button" className="folder-disclosure" aria-label={`${entry.name}, ${count} ${count === 1 ? "item" : "items"}, including subfolders`} aria-expanded={expanded} aria-controls={region} onClick={() => toggle(entry.id)}>
        <svg className="folder-chevron" width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="m6 3 5 5-5 5" /></svg>
        <svg className="folder-mark" width="20" height="20" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7V5a1 1 0 0 1 1-1h5l3 3h8a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V7Z" /></svg>
        <span className="folder-name">{entry.name}</span>
        <span className="folder-count">{count}<span className="sr-only"> {count === 1 ? "item" : "items"}, including subfolders</span></span>
      </button>
      <Link to={folderHref(home.space, entry.id)} className="folder-open" aria-label={`Open ${entry.name}`} title={`Open ${entry.path}`}>
        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8h10m-5-5 5 5-5 5" /></svg>
      </Link>
    </div>
    {drop.feedback}
    <div id={region} hidden={!expanded} className="folder-contents">
      {expanded && <ItemList space={home.space} folder={entry.id} openedPath={entry.path} what={entry.name}
        tree={home} embedded order={sort} empty={<p>This folder is empty.</p>} />}
    </div>
  </li>;
}

export function FolderRows({ home, folder, sort, embedded }: { home: FolderSpace; folder: string; sort: ItemSort; embedded: boolean }) {
  const { opened, collapse } = useContext(Expansion);
  const entries = home.folders.filter((entry) => entry.parent_id === (folder === "unsorted" ? null : folder || null))
    .sort((a, b) => a.name.localeCompare(b.name));
  if (!entries.length) return null;
  return <section className="folder-browser" aria-label={embedded ? "Subfolders" : "Folders"}>
    {!embedded && <div className="folder-browser-heading"><h2>Folders</h2>
      <button type="button" className="folder-collapse" onClick={collapse} disabled={!home.folders.some((entry) => opened.has(entry.id))}>Collapse all</button>
    </div>}
    <ul className="folder-rows">{entries.map((entry) => <FolderBranch key={entry.id} entry={entry} home={home} sort={sort} />)}</ul>
  </section>;
}
