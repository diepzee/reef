/**
 * The folder bar above the files or the artifacts: a picker and the actions on one folder.
 *
 * The tree itself lives in the sidebar, under "Files". This bar is what
 * remains usable on a phone and when the sidebar is folded away.
 *
 * A folder is a record only: filing, moving or renaming never touches a
 * stored file or an artifact. The server decides who may change what; `writable` only
 * hides controls a viewer could not use anyway.
 */

import { useEffect, useState } from "react";

import { apiSend } from "../api";
import type { FileFolder, FolderSpace } from "../useFolders";

/** What the person is typing or confirming right now. */
type Draft = "create" | "rename" | "delete" | null;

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

/** Choose a folder and manage it, at every width. */
export function FileFolders({
  what,
  spaces,
  space,
  folder,
  choose,
  run,
  busy,
}: {
  /** The page it is on: a folder on Files shows and counts both kinds. */
  what: "files" | "artifacts";
  spaces: FolderSpace[];
  space: string;
  folder: string;
  choose: (space: string, folder: string) => void;
  run: (action: () => Promise<unknown>) => Promise<void>;
  busy: boolean;
}) {
  const [draft, setDraft] = useState<Draft>(null);

  // With one space there is nothing to choose: folders go in that space.
  const activeSpace =
    spaces.find((item) => item.space === space) ?? (spaces.length === 1 ? spaces[0] : undefined);
  const home = activeSpace?.space ?? space;
  const active = activeSpace?.folders.find((item) => item.id === folder);

  const everything = (item: FolderSpace) =>
    what === "files" ? item.total_files : item.total_artifacts;
  const unsorted = (item: FolderSpace) =>
    item.unsorted_artifacts + (what === "files" ? item.unsorted_files : 0);
  const inside = (entry: FileFolder) =>
    entry.total_artifact_count + (what === "files" ? entry.total_file_count : 0);

  // A half-typed name belongs to the place it was started in.
  useEffect(() => setDraft(null), [space, folder]);

  /** Send a change and close whatever was being typed. */
  function save(action: () => Promise<unknown>) {
    setDraft(null);
    void run(action);
  }

  return (
    <div className="files-folders" role="group" aria-label="Folders">
      <div className="files-folder-picker">
        <select
          aria-label="Choose folder"
          value={JSON.stringify([space, folder])}
          onChange={(event) => {
            const [alias, id] = JSON.parse(event.target.value) as [string, string];
            choose(alias, id);
          }}
        >
          <option value={JSON.stringify(["", ""])}>All {what}</option>
          {spaces.length > 1 && (
            <option value={JSON.stringify(["", "unsorted"])}>
              Unsorted, all spaces ({spaces.reduce((sum, item) => sum + unsorted(item), 0)})
            </option>
          )}
          {spaces.map((item) => (
            <optgroup key={item.space} label={item.space}>
              <option value={JSON.stringify([item.space, ""])}>
                Everything in {item.space} ({everything(item)})
              </option>
              <option value={JSON.stringify([item.space, "unsorted"])}>
                Unsorted ({unsorted(item)})
              </option>
              {item.folders.map((entry) => (
                <option key={entry.id} value={JSON.stringify([item.space, entry.id])}>
                  {entry.path} ({inside(entry)})
                </option>
              ))}
            </optgroup>
          ))}
        </select>
      </div>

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
                Delete <strong>{active.path}</strong> and its subfolders? The files and
                artifacts in them go to Unsorted. Nothing in them is deleted.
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

    </div>
  );
}
