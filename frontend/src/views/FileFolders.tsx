/**
 * The folder tree beside the file list, and the actions on one folder.
 *
 * A folder is a record only: filing, moving or renaming never touches the
 * stored file. The server decides who may change what; `writable` only
 * hides controls a viewer could not use anyway.
 */

import { useEffect, useState } from "react";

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

/** What the person is typing or confirming right now. */
type Draft = "create" | "rename" | "delete" | null;

/** A small folder glyph. */
function FolderIcon() {
  return (
    <svg className="files-folder-icon" width="14" height="14" viewBox="0 0 16 16" aria-hidden="true">
      <path d="M1.75 4.25a1 1 0 0 1 1-1h3.1l1.4 1.5h6a1 1 0 0 1 1 1v6.5a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1v-8Z" />
    </svg>
  );
}

/** One line to type a folder name in; Enter saves, Escape cancels. */
function NameField({
  label,
  initial,
  onSave,
  onCancel,
}: {
  label: string;
  initial: string;
  onSave: (name: string) => void;
  onCancel: () => void;
}) {
  const [name, setName] = useState(initial);
  return (
    <form
      className="files-folder-name"
      onSubmit={(event) => {
        event.preventDefault();
        if (name.trim()) onSave(name.trim());
      }}
    >
      <label>
        <span>{label}</span>
        <input
          autoFocus
          value={name}
          maxLength={120}
          onChange={(event) => setName(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Escape") onCancel();
          }}
        />
      </label>
      <div className="files-folder-buttons">
        <button type="submit" className="primary" disabled={!name.trim()}>
          Save
        </button>
        <button type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

/** Folder navigation and management, shared by desktop and phone layouts. */
export function FileFolders({
  spaces,
  space,
  folder,
  choose,
  run,
  move,
  busy,
}: {
  spaces: FolderSpace[];
  space: string;
  folder: string;
  choose: (space: string, folder: string) => void;
  run: (action: () => Promise<unknown>) => Promise<void>;
  move: (keys: string[], folder: string | null) => Promise<void>;
  busy: boolean;
}) {
  const [draft, setDraft] = useState<Draft>(null);
  const [over, setOver] = useState<string | null>(null);

  // With one space there is nothing to choose: folders go in that space.
  const activeSpace =
    spaces.find((item) => item.space === space) ?? (spaces.length === 1 ? spaces[0] : undefined);
  const home = activeSpace?.space ?? space;
  const active = activeSpace?.folders.find((item) => item.id === folder);

  // A half-typed name belongs to the place it was started in.
  useEffect(() => setDraft(null), [space, folder]);

  /** Accept only reef file drags; the server still checks access. */
  function drop(event: React.DragEvent, destination: string | null) {
    event.preventDefault();
    setOver(null);
    try {
      const keys: unknown = JSON.parse(event.dataTransfer.getData("application/reef-files"));
      if (Array.isArray(keys) && keys.every((key) => typeof key === "string")) {
        void move(keys, destination);
      }
    } catch {
      /* An unrelated drag carries no files. */
    }
  }

  /** The drag handlers of one drop target, or none for a viewer. */
  function target(writable: boolean, id: string, destination: string | null) {
    if (!writable || busy) return {};
    return {
      onDragOver: (event: React.DragEvent) => {
        event.preventDefault();
        setOver(id);
      },
      onDragLeave: () => setOver((current) => (current === id ? null : current)),
      onDrop: (event: React.DragEvent) => drop(event, destination),
    };
  }

  /** Send a change and close whatever was being typed. */
  function save(action: () => Promise<unknown>) {
    setDraft(null);
    void run(action);
  }

  return (
    <aside className="files-folders" aria-label="File folders">
      <div className="files-folder-picker">
        <select
          aria-label="Choose folder"
          value={JSON.stringify([space, folder])}
          onChange={(event) => {
            const [alias, id] = JSON.parse(event.target.value) as [string, string];
            choose(alias, id);
          }}
        >
          <option value={JSON.stringify(["", ""])}>All files</option>
          {spaces.map((item) => (
            <optgroup key={item.space} label={item.space}>
              <option value={JSON.stringify([item.space, ""])}>
                Everything in {item.space} ({item.total_files})
              </option>
              <option value={JSON.stringify([item.space, "unsorted"])}>
                Unsorted ({item.unsorted_files})
              </option>
              {item.folders.map((entry) => (
                <option key={entry.id} value={JSON.stringify([item.space, entry.id])}>
                  {entry.path} ({entry.file_count})
                </option>
              ))}
            </optgroup>
          ))}
        </select>
      </div>

      <nav className="files-folder-tree" aria-label="Folders by space">
        <button
          type="button"
          className="files-folder-row"
          aria-pressed={!space && !folder}
          onClick={() => choose("", "")}
        >
          <span className="files-folder-label">All files</span>
        </button>

        {spaces.map((item) => (
          <section key={item.space}>
            <h2 className="files-folder-space">{item.space}</h2>
            <button
              type="button"
              className="files-folder-row"
              aria-pressed={space === item.space && !folder}
              onClick={() => choose(item.space, "")}
            >
              <span className="files-folder-label">Everything</span>
              <span className="files-folder-count">{item.total_files}</span>
            </button>
            <button
              type="button"
              className={`files-folder-row ${over === `${item.space}:unsorted` ? "files-folder-over" : ""}`}
              aria-pressed={space === item.space && folder === "unsorted"}
              onClick={() => choose(item.space, "unsorted")}
              {...target(item.writable, `${item.space}:unsorted`, null)}
            >
              <span className="files-folder-label">Unsorted</span>
              <span className="files-folder-count">{item.unsorted_files}</span>
            </button>
            {item.folders.map((entry) => (
              <button
                key={entry.id}
                type="button"
                className={`files-folder-row ${over === entry.id ? "files-folder-over" : ""}`}
                title={entry.path}
                style={{ paddingInlineStart: `${8 + (entry.depth - 1) * 14}px` }}
                aria-pressed={folder === entry.id}
                onClick={() => choose(item.space, entry.id)}
                {...target(item.writable, entry.id, entry.id)}
              >
                <FolderIcon />
                <span className="files-folder-label">{entry.name}</span>
                <span className="files-folder-count">{entry.file_count}</span>
              </button>
            ))}
          </section>
        ))}
      </nav>

      {activeSpace?.writable && (
        <div
          className="files-folder-actions"
          role="group"
          aria-label={active ? `Folder ${active.path}` : `Folders in ${home}`}
        >
          {draft === null && (
            <>
              <button type="button" disabled={busy} onClick={() => setDraft("create")}>
                {active ? "New subfolder" : "New folder"}
              </button>
              {active && (
                <>
                  <button type="button" disabled={busy} onClick={() => setDraft("rename")}>
                    Rename
                  </button>
                  <button
                    type="button"
                    className="files-folder-danger"
                    disabled={busy}
                    onClick={() => setDraft("delete")}
                  >
                    Delete folder
                  </button>
                  {activeSpace.folders.length > 1 && (
                    <label className="files-folder-move">
                      <span>Move this folder into</span>
                      <select
                        disabled={busy}
                        aria-label="Move this folder into"
                        value={active.parent_id ?? ""}
                        onChange={(event) =>
                          void run(() =>
                            apiSend("PATCH", `/api/folders/${active.id}`, {
                              parent_id: event.target.value || null,
                            }),
                          )
                        }
                      >
                        <option value="">Top level</option>
                        {activeSpace.folders
                          .filter(
                            (entry) => entry.id !== active.id && !entry.path.startsWith(`${active.path}/`),
                          )
                          .map((entry) => (
                            <option key={entry.id} value={entry.id}>
                              {entry.path}
                            </option>
                          ))}
                      </select>
                    </label>
                  )}
                </>
              )}
            </>
          )}

          {draft === "create" && (
            <NameField
              label={active ? `New folder in ${active.name}` : `New folder in ${home}`}
              initial=""
              onSave={(name) =>
                save(() => apiSend("POST", "/api/folders", { space: home, name, parent_id: active?.id ?? null }))
              }
              onCancel={() => setDraft(null)}
            />
          )}

          {draft === "rename" && active && (
            <NameField
              label={`New name for ${active.name}`}
              initial={active.name}
              onSave={(name) => save(() => apiSend("PATCH", `/api/folders/${active.id}`, { name }))}
              onCancel={() => setDraft(null)}
            />
          )}

          {draft === "delete" && active && (
            <div className="files-folder-confirm" role="alertdialog" aria-label="Delete folder">
              <p>
                Delete <strong>{active.path}</strong> and its subfolders? The files in them go to
                Unsorted. No file is deleted.
              </p>
              <div className="files-folder-buttons">
                <button
                  type="button"
                  className="danger"
                  disabled={busy}
                  onClick={() =>
                    save(() =>
                      apiSend("DELETE", `/api/folders/${active.id}`).then(() => choose(home, "unsorted")),
                    )
                  }
                >
                  Yes, delete folder
                </button>
                <button type="button" onClick={() => setDraft(null)}>
                  Cancel
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {!activeSpace && spaces.some((item) => item.writable) && (
        <p className="files-folder-hint">Choose a space to make folders in it.</p>
      )}
    </aside>
  );
}
