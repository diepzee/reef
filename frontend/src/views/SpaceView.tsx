/**
 * The page of one space: everything in it, in one list. A folder of the space
 * opens in the same page, by `?folder=` in the address.
 *
 * Leaving and deleting a space live in `MembersSheet`'s danger zone, with the
 * rest of what one does *to* a space rather than *in* it.
 */

import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { useAddFiles } from "../components/AddFiles";
import { AvatarStack } from "../components/Avatar";
import { useFolderActions } from "../components/FolderActions";
import { FolderExpansion } from "../components/FolderState";
import { ItemList } from "../components/ItemList";
import { Menu, MenuCaret, MenuItem } from "../components/Menu";
import { OutsideModelSetting } from "../components/OutsideModelSetting";
import { ResourceLink } from "../components/ResourceLink";
import { useIndex } from "../IndexProvider";
import { announceFoldersChanged, folderHref, useFolders, type FileFolder } from "../useFolders";
import { useMembers } from "../useMembers";
import { useMembersSheet } from "../useMembersSheet";

/** Who sees this space; for a shared one a button that opens the list of members. */
function People({ space }: { space: string }) {
  const { members, error } = useMembers(space);
  const { openMembers } = useMembersSheet();
  if (space === "personal") return <span className="space-people">only you</span>;
  if (error) return <span className="space-people">{error}</span>;
  if (!members) return null;
  const count = members.members.length;
  return (
    <button type="button" className="space-people" onClick={() => openMembers(space)} title="Everyone here sees everything in this space">
      <AvatarStack people={members.members.map((member) => ({ name: member.display_name, src: member.avatar }))} size="sm" />
      {count} {count === 1 ? "person" : "people"}
      <span className="sr-only">, members of {space}</span>
    </button>
  );
}

/** The engrams that steer the assistant. They are no content, so they stand apart. */
function ReefsOwn({ space }: { space: string }) {
  const { rawIndex } = useIndex();
  const own =
    rawIndex?.spaces
      .find((entry) => entry.alias === space)
      ?.engrams.filter((engram) => engram.path.startsWith("meta/")) ?? [];
  if (own.length === 0) return null;
  return (
    <details className="reefs-own">
      <summary>What steers your assistant ({own.length})</summary>
      <ul>
        {own.map((engram) => (
          <li key={engram.path}>
            <ResourceLink space={space} path={engram.path}>
              {engram.title || engram.path}
            </ResourceLink>
          </li>
        ))}
      </ul>
    </details>
  );
}

export default function SpaceView() {
  const { space = "" } = useParams<{ space: string }>();
  const folder = useSearchParams()[0].get("folder") ?? "";
  const navigate = useNavigate();
  const { index, error } = useIndex();
  const { spaces, failed, pending } = useFolders();

  const home = spaces.find((entry) => entry.space === space);
  const open = home?.folders.find((entry) => entry.id === folder);
  const available = !failed && Boolean(home) && (!folder || folder === "unsorted" || Boolean(open));
  const { create, change, form } = useFolderActions(available ? home : undefined, open);

  const adding = useAddFiles({ space, folder: open?.path, folderId: folder && folder !== "unsorted" ? folder : undefined }, available && (home?.writable ?? false));

  if (index && !index.spaces.some((entry) => entry.alias === space)) {
    return <div className="notice">You have no space called {space}.</div>;
  }

  /** The folders above the open one, the highest first. */
  const above: FileFolder[] = [];
  for (let id = open?.parent_id; id; ) {
    const next: FileFolder | undefined = home?.folders.find((entry) => entry.id === id);
    if (!next) break;
    above.unshift(next);
    id = next.parent_id;
  }
  const title = !folder ? space : folder === "unsorted" ? "Not in a folder" : (open?.name ?? (home ? "This folder is gone" : "…"));

  return (
    <div>
      {folder && (
        <nav className="space-up" aria-label="Back to">
          <Link to={folderHref(space, "")}>← {space}</Link>
          {above.map((entry) => (
            <Link key={entry.id} to={folderHref(space, entry.id)}>
              {entry.name}
            </Link>
          ))}
        </nav>
      )}
      <div className="space-head">
        <h1 title={open?.path}>{title}</h1>
        {!folder && <People space={space} />}
        <div className="space-do">
          {change && (
            <Menu name="Change this folder" label="⋯" align="right">
              {change}
            </Menu>
          )}
          {create && folder !== "unsorted" && (
            <Menu name="New" label={<>New<MenuCaret /></>} align="right" className="space-new">
              <MenuItem label="Engram" onSelect={() => void navigate(`/s/${encodeURIComponent(space)}/new${open ? `?folder=${encodeURIComponent(open.id)}` : ""}`)} />
              <MenuItem label="Files…" onSelect={adding.choose} />
              {create}
            </Menu>
          )}
        </div>
      </div>
      {form}
      {adding.panel}
      {error && <div className="notice">{error}</div>}
      {failed && <div role="alert" className="notice">Could not load the folders. <button type="button" onClick={announceFoldersChanged}>Try again</button></div>}

      {pending ? <p role="status" className="muted">Loading folders…</p> : <FolderExpansion key={space} space={space}><ItemList
        key={space}
        space={space}
        folder={folder}
        openedPath={open?.path ?? ""}
        what={title}
        tree={available ? home : undefined}
        empty={<p>{folder ? "Nothing in this folder yet." : "Nothing here yet."}</p>}
      /></FolderExpansion>}

      {!folder && (
        <>
          <ReefsOwn space={space} />
          <OutsideModelSetting key={space} alias={space} />
        </>
      )}
    </div>
  );
}
