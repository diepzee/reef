/**
 * What a person does with folders: make one, and rename, move or delete the one
 * that is open. `useFolderActions` gives the page items for its menus, and the
 * form that follows a choice.
 *
 * A folder is a record only: none of this touches a file or an artifact.
 */

import { useEffect, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import { apiSend } from "../api";
import { announceFoldersChanged, folderHref, type FileFolder, type FolderSpace } from "../useFolders";
import { MenuItem } from "./Menu";

type Draft = "create" | "rename" | "move" | "delete" | null;

/** One line to type a folder name in; Enter saves, Escape cancels. */
function NameField({ label, initial, busy, onSave, onCancel }: {
  label: string;
  initial: string;
  busy: boolean;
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
        <button type="submit" className="primary" disabled={busy || !name.trim()}>
          Save
        </button>
        <button type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

export function useFolderActions(
  /** The space, once its folders are loaded. */
  home: FolderSpace | undefined,
  /** The folder that is open, if one is. */
  open: FileFolder | undefined,
): {
  /** Starts a folder here; absent for who may not. */
  create: ReactNode;
  /** Changes the folder that is open; absent without one. */
  change: ReactNode;
  form: ReactNode;
} {
  const navigate = useNavigate();
  const [draft, setDraft] = useState<Draft>(null);
  const [parent, setParent] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  // A half-typed name belongs to the place it was started in.
  const place = `${home?.space ?? ""}/${open?.id ?? ""}`;
  useEffect(() => {
    setDraft(null);
    setProblem(null);
  }, [place]);

  if (!home?.writable) return { create: null, change: null, form: null };

  const cancel = () => {
    setDraft(null);
    setProblem(null);
  };

  /** Send a change; what was typed stays when it is refused. */
  async function save(action: () => Promise<unknown>) {
    setBusy(true);
    setProblem(null);
    try {
      await action();
      setDraft(null);
      announceFoldersChanged();
    } catch (failure) {
      setProblem(failure instanceof Error ? failure.message : "Could not change the folder.");
    } finally {
      setBusy(false);
    }
  }

  // A folder cannot go into itself or into one of its own.
  const destinations = open
    ? home.folders.filter((entry) => entry.id !== open.id && !entry.path.startsWith(`${open.path}/`))
    : [];

  const create = <MenuItem label={open ? "Subfolder" : "Folder"} onSelect={() => setDraft("create")} />;
  const change = open && (
    <>
      <MenuItem label="Rename" onSelect={() => setDraft("rename")} />
      {(destinations.length > 0 || open.parent_id) && (
        <MenuItem
          label="Move"
          onSelect={() => {
            setParent(open.parent_id ?? "");
            setDraft("move");
          }}
        />
      )}
      <MenuItem label="Delete folder" danger onSelect={() => setDraft("delete")} />
    </>
  );

  const form = (
    <>
      {problem && (
        <div role="alert" className="notice">
          {problem}
        </div>
      )}
      {draft === "create" && (
        <NameField
          label={`New folder in ${open?.name ?? home.space}`}
          initial=""
          busy={busy}
          onSave={(name) =>
            void save(() => apiSend("POST", "/api/folders", { space: home.space, name, parent_id: open?.id ?? null }))
          }
          onCancel={cancel}
        />
      )}
      {draft === "rename" && open && (
        <NameField
          label={`New name for ${open.name}`}
          initial={open.name}
          busy={busy}
          onSave={(name) => void save(() => apiSend("PATCH", `/api/folders/${open.id}`, { name }))}
          onCancel={cancel}
        />
      )}
      {draft === "move" && open && (
        <form
          className="files-folder-name"
          onSubmit={(event) => {
            event.preventDefault();
            void save(() => apiSend("PATCH", `/api/folders/${open.id}`, { parent_id: parent || null }));
          }}
        >
          <label>
            <span>Move {open.name} into</span>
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
            <button type="submit" className="primary" disabled={busy || parent === (open.parent_id ?? "")}>
              Move
            </button>
            <button type="button" onClick={cancel}>
              Cancel
            </button>
          </div>
        </form>
      )}
      {draft === "delete" && open && (
        <div className="files-folder-confirm" role="alertdialog" aria-label="Delete folder">
          <p>
            Delete <strong>{open.path}</strong> and its subfolders? Nothing in them is deleted: the engrams, files and
            artifacts are then not in a folder.
          </p>
          <div className="files-folder-buttons">
            <button
              type="button"
              className="danger"
              disabled={busy}
              onClick={() =>
                void save(async () => {
                  await apiSend("DELETE", `/api/folders/${open.id}`);
                  void navigate(folderHref(home.space, open.parent_id ?? ""), { replace: true });
                })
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
    </>
  );
  return { create, change, form };
}
