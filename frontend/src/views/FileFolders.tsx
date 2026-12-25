/**
 * The head of the Files and the Artifacts page: the open folder is the title,
 * the title is the folder picker, and "⋯" holds what can be done with folders.
 *
 * The tree itself also lives in the sidebar, under "Files". This one is what
 * remains usable on a phone and when the sidebar is folded away.
 *
 * A folder is a record only: filing, moving or renaming never touches a
 * stored file or an artifact. The server decides who may change what; `writable` only
 * hides controls a viewer could not use anyway.
 */

import { useEffect, useRef, useState } from "react";

import { apiSend } from "../api";
import { Menu, MenuCaret, MenuGroup, MenuItem } from "../components/Menu";
import type { FileFolder, FolderSpace } from "../useFolders";

/** What the person is typing or confirming right now; a new folder needs its space. */
type Draft = { kind: "create"; space: string } | { kind: "rename" | "move" | "delete" } | null;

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

/** Say a number of things in words, such as "1 file" or "3 artifacts". */
function counted(count: number, one: string): string {
  return `${count} ${count === 1 ? one : `${one}s`}`;
}

/** The title of the page, and everything a person does with folders. */
export function FileFolders({
  what,
  spaces,
  space,
  folder,
  choose,
  run,
  busy,
  shown,
}: {
  /** The page it is on: a folder on Files shows and counts both kinds. */
  what: "files" | "artifacts";
  spaces: FolderSpace[];
  space: string;
  folder: string;
  choose: (space: string, folder: string) => void;
  run: (action: () => Promise<unknown>) => Promise<void>;
  busy: boolean;
  /** How many of each the list has; null while it loads. */
  shown: { files?: number; artifacts?: number } | null;
}) {
  const [draft, setDraft] = useState<Draft>(null);
  const [parent, setParent] = useState("");
  const more = useRef<HTMLButtonElement | null>(null);

  // With one space there is nothing to choose: folders go in that space.
  const activeSpace =
    spaces.find((item) => item.space === space) ?? (spaces.length === 1 ? spaces[0] : undefined);
  const active = activeSpace?.folders.find((item) => item.id === folder);
  const title =
    folder === "unsorted" ? "Unsorted" : folder ? (active?.name ?? "Folder") : `All ${what}`;

  // A folder brings its space along. Leaving the folder lets go of that space;
  // a space the person chose by itself stays.
  const kept = active ? "" : space;
  const scope = kept && activeSpace ? [activeSpace] : spaces;
  const everything = scope.reduce(
    (sum, item) => sum + (what === "files" ? item.total_files : item.total_artifacts),
    0,
  );
  const unsorted = scope.reduce(
    (sum, item) => sum + item.unsorted_artifacts + (what === "files" ? item.unsorted_files : 0),
    0,
  );
  const inside = (entry: FileFolder) =>
    entry.total_artifact_count + (what === "files" ? entry.total_file_count : 0);

  // Without a space to go by, a new folder can go in any the person may change.
  const targets = activeSpace ? [activeSpace] : spaces;
  const writable = targets.filter((item) => item.writable);
  const destinations =
    activeSpace?.folders.filter(
      (entry) => active && entry.id !== active.id && !entry.path.startsWith(`${active.path}/`),
    ) ?? [];

  // A half-typed name belongs to the place it was started in.
  useEffect(() => setDraft(null), [space, folder]);

  /** Send a change and close whatever was being typed. */
  function save(action: () => Promise<unknown>) {
    cancel();
    void run(action);
  }

  function cancel() {
    setDraft(null);
    more.current?.focus();
  }

  const said = shown && [
    ...(shown.files === undefined ? [] : [counted(shown.files, "file")]),
    ...(shown.artifacts === undefined ? [] : [counted(shown.artifacts, "artifact")]),
  ].join(", ");

  return (
    <div className="list-head">
      <div className="list-title">
        <h1 title={active?.path}>
          <Menu
            name={`${title}, choose folder`}
            label={<><span className="menu-button-text">{title}</span><MenuCaret /></>}
          >
            <MenuItem
              label={`All ${what}`}
              count={everything}
              checked={folder === ""}
              onSelect={() => choose(kept, "")}
            />
            <MenuItem
              label="Unsorted"
              count={unsorted}
              checked={folder === "unsorted"}
              onSelect={() => choose(kept, "unsorted")}
            />
            {spaces.filter((item) => item.folders.length > 0).map((item) => (
              <MenuGroup key={item.space} label={item.space}>
                {item.folders.map((entry) => (
                  <MenuItem
                    key={entry.id}
                    label={entry.name}
                    name={entry.path}
                    count={inside(entry)}
                    depth={entry.depth}
                    checked={folder === entry.id}
                    onSelect={() => choose(item.space, entry.id)}
                  />
                ))}
              </MenuGroup>
            ))}
          </Menu>
        </h1>
        <span className="list-total" aria-live="polite" title={said || undefined}>
          {shown && (
            <>
              <span aria-hidden="true">{(shown.files ?? 0) + (shown.artifacts ?? 0)}</span>
              <span className="sr-only">{said}</span>
            </>
          )}
        </span>
        {writable.length > 0 && (
          <Menu name="Folder actions" label="⋯" className="list-more" trigger={more}>
            {writable.map((item) => (
              <MenuItem
                key={item.space}
                label={
                  active ? "New subfolder" : writable.length > 1 ? `New folder in ${item.space}` : "New folder"
                }
                disabled={busy}
                onSelect={() => setDraft({ kind: "create", space: item.space })}
              />
            ))}
            {active && (
              <>
                <MenuItem label="Rename" disabled={busy} onSelect={() => setDraft({ kind: "rename" })} />
                {(destinations.length > 0 || active.parent_id) && (
                  <MenuItem
                    label="Move"
                    disabled={busy}
                    onSelect={() => {
                      setParent(active.parent_id ?? "");
                      setDraft({ kind: "move" });
                    }}
                  />
                )}
                <MenuItem
                  label="Delete folder"
                  danger
                  disabled={busy}
                  onSelect={() => setDraft({ kind: "delete" })}
                />
              </>
            )}
          </Menu>
        )}
      </div>

      {draft?.kind === "create" && (
        <NameField
          label={`New folder in ${active ? active.name : draft.space}`}
          initial=""
          onSave={(name) =>
            save(() =>
              apiSend("POST", "/api/folders", { space: draft.space, name, parent_id: active?.id ?? null }),
            )
          }
          onCancel={cancel}
        />
      )}

      {draft?.kind === "rename" && active && (
        <NameField
          label={`New name for ${active.name}`}
          initial={active.name}
          onSave={(name) => save(() => apiSend("PATCH", `/api/folders/${active.id}`, { name }))}
          onCancel={cancel}
        />
      )}

      {draft?.kind === "move" && active && (
        <form
          className="files-folder-name"
          onSubmit={(event) => {
            event.preventDefault();
            save(() => apiSend("PATCH", `/api/folders/${active.id}`, { parent_id: parent || null }));
          }}
        >
          <label>
            <span>Move {active.name} into</span>
            <select autoFocus value={parent} onChange={(event) => setParent(event.target.value)}>
              <option value="">Top level</option>
              {destinations.map((entry) => (
                <option key={entry.id} value={entry.id}>
                  {entry.path}
                </option>
              ))}
            </select>
          </label>
          <div className="files-folder-buttons">
            <button type="submit" className="primary" disabled={parent === (active.parent_id ?? "")}>
              Move
            </button>
            <button type="button" onClick={cancel}>
              Cancel
            </button>
          </div>
        </form>
      )}

      {draft?.kind === "delete" && active && (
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
                  apiSend("DELETE", `/api/folders/${active.id}`).then(() =>
                    choose(activeSpace?.space ?? space, "unsorted"),
                  ),
                )
              }
            >
              Yes, delete folder
            </button>
            <button type="button" autoFocus onClick={cancel}>
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
