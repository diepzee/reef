/** The panel beside the list: what a file looks like or says, and its details. */

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, apiGet } from "../api";
import {
  KIND_SINGULAR,
  describes,
  displayNameOf,
  fileRef,
  formatBadgeOf,
  fullDateOf,
  hrefOf,
  kindOf,
  markOf,
  readingOf,
  sizeOf,
  thumbnailOf,
  type LibraryFile,
} from "../libraryFile";
import { FileMark } from "./FileMark";
import { TagEditor } from "./Tags";

/** The types the server lets a browser show in place. */
const SHOWN_IN_PLACE = new Set(["image/png", "image/jpeg", "image/gif", "image/webp", "image/avif"]);

interface ReadPage {
  page: number;
  pages: number;
  text: string;
}

/** The text Reef read from a file, one page at a time. */
function ReadText({ file, start, quiet = false, onUnavailable }: { file: LibraryFile; start: number; quiet?: boolean; onUnavailable?: () => void }) {
  const [number, setNumber] = useState(start);
  const [read, setRead] = useState<ReadPage | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let current = true;
    setFailed(false);
    const where = new URLSearchParams({ space: file.space, key: file.key, page: String(number) });
    apiGet<ReadPage>(`/api/files/text?${where}`)
      .then((found) => current && setRead(found))
      .catch((error: unknown) => {
        if (!current) return;
        if (error instanceof ApiError && error.status === 404 && onUnavailable) onUnavailable();
        else setFailed(true);
      });
    return () => {
      current = false;
    };
  }, [file.space, file.key, number, onUnavailable]);

  if (failed) return <p className="files-preview-none muted">The text could not be loaded.</p>;
  if (!read) return <p className="files-preview-none muted">Loading…</p>;
  if (read.pages === 0) {
    // With a picture above, a file without text needs no apology.
    if (quiet) return null;
    return (
      <p className="files-preview-none muted">
        Reef has no text of this file to show. Open the file to see it.
      </p>
    );
  }
  return (
    <div className="files-preview-read">
      <div className="files-preview-pager">
        <span>
          Text read from the file{read.pages > 1 ? ` · page ${read.page} of ${read.pages}` : ""}
        </span>
        {read.pages > 1 && (
          <span className="files-preview-steps">
            <button type="button" aria-label="Previous page" disabled={read.page <= 1} onClick={() => setNumber(read.page - 1)}>
              ‹
            </button>
            <button type="button" aria-label="Next page" disabled={read.page >= read.pages} onClick={() => setNumber(read.page + 1)}>
              ›
            </button>
          </span>
        )}
      </div>
      <div className="files-preview-text" tabIndex={0}>
        {read.text.trim() || "This page has no text."}
      </div>
    </div>
  );
}

export function FilePreview({
  file,
  page,
  onClose,
  onStep,
  onMove,
  mayWrite,
  onTags,
  onUnavailable,
}: {
  file: LibraryFile;
  /** The page a search found; null to start at the first. */
  page: number | null;
  onClose: () => void;
  /** Go to the file above (-1) or below (1) in the list. */
  onStep?: (by: number) => void;
  onMove?: () => void;
  mayWrite: boolean;
  /** The file's tags after a change. */
  onTags: (tags: string[]) => void;
  /** Clear a containing preview if access disappears between metadata and text. */
  onUnavailable?: () => void;
}) {
  const kind = kindOf(file);
  const name = displayNameOf(file);
  const [brokenImage, setBrokenImage] = useState<string | null>(null);
  const isImage = SHOWN_IN_PLACE.has(file.mime);
  // The small picture the server made, when there is one: a PDF's first
  // page, or a lighter copy of an image. Only Open fetches the original.
  const picture = file.thumbnail ? thumbnailOf(file) : null;

  return (
    <aside id="file-preview" className="files-preview" aria-label={`Preview of ${name.text}`}>
      <div className="files-preview-head">
        <FileMark type={markOf(file)} label={formatBadgeOf(file)} picture={null} />
        <h2 className="files-preview-name" title={name.text}>
          {name.text}
        </h2>
        <span className="files-preview-steps">
          {onStep && <><button type="button" aria-label="Previous file" title="Previous file (↑)" onClick={() => onStep(-1)}>
            ↑
          </button>
          <button type="button" aria-label="Next file" title="Next file (↓)" onClick={() => onStep(1)}>
            ↓
          </button></>}
          <button type="button" aria-label="Close preview" title="Close (Esc)" onClick={onClose}>
            ✕
          </button>
        </span>
      </div>

      <div className="files-preview-body">
        {isImage && !picture && <p className="files-preview-none muted">No preview available.</p>}
        {picture && brokenImage !== fileRef(file) && (
          <a href={hrefOf(file)} target="_blank" rel="noreferrer" className="files-preview-image">
            <img
              src={picture}
              alt={describes(file) ? file.description : name.text}
              onError={() => setBrokenImage(fileRef(file))}
            />
          </a>
        )}
        {picture && brokenImage === fileRef(file) && (
          <p className="files-preview-none muted">The picture could not be loaded.</p>
        )}
        {!isImage && <ReadText key={`text of ${fileRef(file)}`} file={file} start={page ?? 1} quiet={Boolean(picture) && brokenImage !== fileRef(file)} onUnavailable={onUnavailable} />}

      {describes(file) ? (
        <div className="files-detail-note">
          <div className="files-detail-label">Description</div>
          <p className="files-detail-desc">{file.description}</p>
        </div>
      ) : (
        <p className="files-detail-empty muted">
          {file.dropped ? "Added from a file drop." : "No description."}
        </p>
      )}

      <TagEditor
        key={`tags of ${fileRef(file)}`}
        thing={fileRef(file)}
        space={file.space}
        tags={file.tags}
        mayWrite={mayWrite}
        onChange={onTags}
      />

      <dl className="files-detail-facts">
        <div>
          <dt>Type</dt>
          <dd>
            {KIND_SINGULAR[kind]}
            {file.mime && <span className="files-detail-mime"> · {file.mime}</span>}
          </dd>
        </div>
        <div>
          <dt>Size</dt>
          <dd>{sizeOf(file.size)}</dd>
        </div>
        <div>
          <dt>Added</dt>
          <dd>{fullDateOf(file.added)}</dd>
        </div>
        <div>
          <dt>Reading</dt>
          <dd>{readingOf(file)}</dd>
        </div>
        <div>
          <dt>Space</dt>
          <dd>
            <Link to={`/s/${encodeURIComponent(file.space)}`}>{file.space}</Link>
          </dd>
        </div>
        {file.engram && (
          <div>
            <dt>Engram</dt>
            <dd>
              <Link to={`/s/${encodeURIComponent(file.space)}/engram/${file.engram.path}`}>
                {file.engram.title}
              </Link>
            </dd>
          </div>
        )}
      </dl>

      </div>

      <div className="files-detail-actions files-preview-actions">
        <span className="files-detail-folder">{file.folder ? `Folder: ${file.folder.path}` : "Not in a folder"}</span>
        {onMove && (
          <button type="button" onClick={onMove}>
            Move to…
          </button>
        )}
        <a href={hrefOf(file)} target="_blank" rel="noreferrer" className="button files-open-link">
          Open file
        </a>
      </div>
    </aside>
  );
}
