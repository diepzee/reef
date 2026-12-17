import { apiSend } from "../api";

export interface FileFolder {
  id: string;
  name: string;
  path: string;
  parent_id: string | null;
  depth: number;
  file_count: number;
  total_file_count: number;
}

export interface FolderSpace {
  space: string;
  writable: boolean;
  total_files: number;
  unsorted_files: number;
  folders: FileFolder[];
}

/** Folder navigation and management, shared by desktop and phone layouts. */
export function FileFolders({ spaces, space, folder, choose, run, move, busy }: {
  spaces: FolderSpace[];
  space: string;
  folder: string;
  choose: (space: string, folder: string) => void;
  run: (action: () => Promise<unknown>) => Promise<void>;
  move: (keys: string[], folder: string | null) => Promise<void>;
  busy: boolean;
}) {
  /** Ask for a name and create a root or child folder. */
  function create(alias: string, parent: string | null) {
    const name = window.prompt("Folder name");
    if (name !== null) void run(() => apiSend("POST", "/api/folders", { space: alias, name, parent_id: parent }));
  }
  /** Accept only reef file drags and leave server-side access checks authoritative. */
  function drop(event: React.DragEvent, destination: string | null) {
    event.preventDefault();
    try {
      const keys: unknown = JSON.parse(event.dataTransfer.getData("application/reef-files"));
      if (Array.isArray(keys) && keys.every((key) => typeof key === "string")) void move(keys, destination);
    } catch { /* An unrelated drag has no file selection. */ }
  }
  const activeSpace = spaces.find((item) => item.space === space);
  const active = activeSpace?.folders.find((item) => item.id === folder);
  return <aside className="files-folders" aria-label="File folders">
    <div className="files-folder-picker">
      <label>Folder
        <select aria-label="Choose folder" value={JSON.stringify([space, folder])} onChange={(event) => {
          const [alias, id] = JSON.parse(event.target.value) as [string, string];
          choose(alias, id);
        }}>
          <option value={JSON.stringify(["", ""])}>All files</option>
          {spaces.map((item) => <optgroup key={item.space} label={item.space}>
            <option value={JSON.stringify([item.space, ""])}>All files ({item.total_files})</option>
            <option value={JSON.stringify([item.space, "unsorted"])}>Unsorted ({item.unsorted_files})</option>
            {item.folders.map((entry) => <option key={entry.id} value={JSON.stringify([item.space, entry.id])}>{entry.path} ({entry.file_count})</option>)}
          </optgroup>)}
        </select>
      </label>
    </div>
    <nav className="files-folder-tree" aria-label="Folders by space">
      <button type="button" aria-pressed={!space && !folder} onClick={() => choose("", "")}>All files</button>
      {spaces.map((item) => <section key={item.space}>
        <h2>{item.space}</h2>
        <button type="button" aria-pressed={space === item.space && !folder} onClick={() => choose(item.space, "")}>All files ({item.total_files})</button>
        <button type="button" aria-pressed={space === item.space && folder === "unsorted"} onClick={() => choose(item.space, "unsorted")}
          onDragOver={item.writable && !busy ? (event) => event.preventDefault() : undefined}
          onDrop={item.writable && !busy ? (event) => drop(event, null) : undefined}>Unsorted ({item.unsorted_files})</button>
        {item.folders.map((entry) => <button key={entry.id} type="button" title={entry.path}
          style={{ paddingInlineStart: `${entry.depth}rem` }} aria-pressed={folder === entry.id}
          onClick={() => choose(item.space, entry.id)}
          onDragOver={item.writable && !busy ? (event) => event.preventDefault() : undefined}
          onDrop={item.writable && !busy ? (event) => drop(event, entry.id) : undefined}>{entry.name} ({entry.file_count})</button>)}
      </section>)}
    </nav>
    {activeSpace?.writable && <div className="files-folder-actions">
      <button disabled={busy} type="button" onClick={() => create(space, active?.id ?? null)}>{active ? "New subfolder" : "New folder"}</button>
      {active && <>
        <button disabled={busy} type="button" onClick={() => {
          const name = window.prompt("Folder name", active.name);
          if (name !== null) void run(() => apiSend("PATCH", `/api/folders/${active.id}`, { name }));
        }}>Rename folder</button>
        <label>Move folder to
          <select disabled={busy} aria-label="Move folder to" value={active.parent_id ?? ""} onChange={(event) => void run(() => apiSend("PATCH", `/api/folders/${active.id}`, { parent_id: event.target.value || null }))}>
            <option value="">Space root</option>
            {activeSpace.folders.filter((entry) => entry.id !== active.id && !entry.path.startsWith(`${active.path}/`)).map((entry) => <option key={entry.id} value={entry.id}>{entry.path}</option>)}
          </select>
        </label>
        <button disabled={busy} type="button" onClick={() => {
          if (window.confirm(`Delete “${active.path}” and its subfolders? Their files go to Unsorted. No files are deleted.`)) void run(() => apiSend("DELETE", `/api/folders/${active.id}`).then(() => choose(space, "unsorted")));
        }}>Delete folder</button>
      </>}
    </div>}
  </aside>;
}
