/** One engram, artifact or file in the list; all three look and work the same. */

import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { kindName } from "../artifactSvg";
import {
  describes,
  displayNameOf,
  formatBadgeOf,
  fullDateOf,
  kindOf,
  markOf,
  readingAttentionOf,
  sizeOf,
  thumbnailOf,
  type LibraryFile,
} from "../libraryFile";
import { relativeTime } from "../relativeTime";
import { artifactUrl } from "../resourceUrls";
import { thingOf, type Item } from "../useItems";
import { FileMark } from "./FileMark";
import { KindIcon } from "./KindIcon";
import { ResourceLink } from "./ResourceLink";
import { TagLinks } from "./Tags";

/** What a reader calls the thing. */
export function nameOf(item: Item): string {
  if (item.kind === "file") return displayNameOf(item.file).text;
  if (item.kind === "engram") return item.engram.title || item.engram.path;
  return item.artifact.title;
}

/** The line under the name: what it is, or where the search found it. */
function explained(item: Item): string {
  if (item.match === "text") return item.page ? `Found in the text, page ${item.page}` : "Found in the text";
  if (item.kind === "engram") return item.match === "path" ? item.engram.path : item.engram.description;
  if (item.kind === "artifact") return `${kindName(item.artifact.artifact_kind)} · ${item.artifact.description}`;
  const { file } = item;
  return describes(file) ? file.description : `${formatBadgeOf(file)} · ${sizeOf(file.size)}`;
}

function Mark({ item }: { item: Item }) {
  if (item.kind !== "file") return <KindIcon of={item.kind} />;
  const { file } = item;
  const picture = file.thumbnail && kindOf(file) === "image" ? thumbnailOf(file) : null;
  return <FileMark type={markOf(file)} label={formatBadgeOf(file)} picture={picture} />;
}

const KIND = { engram: "Engram", artifact: "Artifact", file: "File" };

export function ItemRow({ item, showSpace, folder, open, onPreview, pick }: {
  item: Item;
  showSpace: boolean;
  /** The folder it is in, as seen from here; null to say nothing. */
  folder: string | null;
  /** True while its preview is open; only files have one. */
  open: boolean;
  onPreview: (file: LibraryFile) => void;
  /** Lets the person tick the row and drag it; absent where they may not. */
  pick?: { picked: boolean; toggle: () => void; drag: (event: React.DragEvent) => void; dragged: (event: React.DragEvent) => void };
}) {
  const thing = thingOf(item);
  const name = nameOf(item);
  const when = item.kind === "engram" ? item.engram.updated : item.kind === "artifact" ? item.artifact.updated_at : item.file.added;
  const attention = item.kind === "file" ? readingAttentionOf(item.file) : null;
  const words: ReactNode = (
    <>
      <span className="sr-only">{KIND[item.kind]}: </span>
      {name}
    </>
  );

  return (
    <li className={`item ${open ? "item-open" : ""}`} draggable={Boolean(pick)} onDragStart={pick?.drag} onDragEnd={pick?.dragged}>
      {pick && (
        <input type="checkbox" className="files-pick" aria-label={`Select ${name}`} checked={pick.picked} onChange={pick.toggle} />
      )}
      <Mark item={item} />
      <div className="item-text">
        <div className="item-line">
          {item.kind === "engram" && (
            <ResourceLink space={item.engram.space} path={item.engram.path} className="item-name" title={name} draggable={false}>
              {words}
            </ResourceLink>
          )}
          {item.kind === "artifact" && (
            <Link to={artifactUrl(item.artifact.space, item.artifact.artifact)} className="item-name" title={name} draggable={false}>
              {words}
            </Link>
          )}
          {item.kind === "file" && (
            <button
              type="button"
              className="item-name"
              title={name}
              aria-expanded={open}
              aria-controls={open ? "file-preview" : undefined}
              onClick={() => onPreview(item.file)}
            >
              {words}
            </button>
          )}
          <TagLinks tags={thing.tags} most={item.match === "tag" ? undefined : 2} />
        </div>
        <div className="item-about">{explained(item)}</div>
      </div>
      <div className="item-meta">
        {attention && <span className={`files-attention-${attention.tone}`}>{attention.label}</span>}
        {folder && <span className="item-folder" title={folder}>{folder}</span>}
        {showSpace && <span>{thing.space}</span>}
        <time dateTime={when} title={fullDateOf(when)}>{relativeTime(when)}</time>
      </div>
    </li>
  );
}
