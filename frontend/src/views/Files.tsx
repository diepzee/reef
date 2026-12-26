/**
 * The file library: every stored file the person can see, organized by space,
 * type or date, with descriptions kept on demand.
 *
 * Files live in spaces, so the list covers the person's own space and the
 * shared ones alike. A file does not record who added it, so the page
 * cannot offer "added by me"; space and file type are the honest cuts.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { ApiError, apiGet, apiSend } from "../api";
import { ArtifactRows } from "../components/ArtifactRows";
import { FileMark, type FileMarkType } from "../components/FileMark";
import { ListGroup, ListToolbar } from "../components/ListToolbar";
import { MoveTo } from "../components/MoveTo";
import { TagEditor, TagLinks, TagMany } from "../components/Tags";
import type { Tagged } from "../tags";
import { inFolder, matchesWords, useArtifacts } from "../useArtifacts";
import { FileFolders } from "./FileFolders";
import { FOLDERS_CHANGED, announceFoldersChanged, useFolders } from "../useFolders";
import { readTime, relativeTime } from "../relativeTime";

export type FileKind = "pdf" | "image" | "document" | "text" | "other";
export type FileSort = "newest" | "oldest" | "name" | "largest";
export type FileGroup = "space" | "kind" | "date" | "none";

export interface LibraryFile {
  space: string;
  key: string;
  filename: string;
  kind?: FileKind;
  mime: string;
  size: number;
  description: string;
  added: string;
  text_status: string | null;
  pages: number | null;
  engram: { path: string; title: string } | null;
  dropped: boolean;
  folder?: { id: string; path: string; name: string } | null;
  tags?: string[];
  /** Where a search found the file; absent or null without a search. */
  /** True when the server holds a small picture of the file. */
  thumbnail?: boolean;
  match?: "name" | "description" | "tag" | "text" | null;
  match_page?: number | null;
}

interface Listing {
  total: number;
  spaces: string[];
  space_counts?: Record<string, number>;
  kind_counts?: Record<string, number>;
  files: LibraryFile[];
}

interface FileGroupSection {
  id: string;
  label: string;
  space?: string;
  kind?: FileKind;
  files: LibraryFile[];
}

const PAGE = 50;

const KIND_ORDER: readonly FileKind[] = ["pdf", "image", "document", "text", "other"];

const KIND_PLURAL: Record<FileKind, string> = {
  pdf: "PDFs",
  image: "Images",
  document: "Documents",
  text: "Text",
  other: "Other",
};

const KIND_SINGULAR: Record<FileKind, string> = {
  pdf: "PDF",
  image: "Image",
  document: "Document",
  text: "Text",
  other: "File",
};

const UNTITLED_LABEL: Record<FileKind, string> = {
  pdf: "Untitled PDF",
  image: "Untitled image",
  document: "Untitled document",
  text: "Untitled text",
  other: "Untitled file",
};

const SORT_OPTIONS: ReadonlyArray<{ value: FileSort; label: string }> = [
  { value: "newest", label: "Newest" },
  { value: "oldest", label: "Oldest" },
  { value: "name", label: "Name" },
  { value: "largest", label: "Largest" },
];

const STORAGE_KEY_RE =
  /^(?:[0-9a-f]{32}-[0-9a-f]{16}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{32,})$/i;
const CONTROL_RE = /[\x00-\x1f\x7f]+/g;

const DOCUMENT_MIMES = new Set([
  "application/msword",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  "application/vnd.ms-excel",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  "application/vnd.ms-powerpoint",
  "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  "application/vnd.oasis.opendocument.text",
  "application/vnd.oasis.opendocument.spreadsheet",
  "application/vnd.oasis.opendocument.presentation",
  "application/rtf",
  "text/rtf",
]);

const TEXT_MIMES = new Set([
  "application/json",
  "application/xml",
  "application/yaml",
  "application/x-yaml",
]);

const IMAGE_SUFFIXES = new Set([
  "png",
  "jpg",
  "jpeg",
  "gif",
  "webp",
  "heic",
  "heif",
  "tif",
  "tiff",
  "avif",
  "bmp",
  "svg",
]);

const DOCUMENT_SUFFIXES = new Set([
  "docx",
  "doc",
  "xlsx",
  "xls",
  "pptx",
  "ppt",
  "odt",
  "ods",
  "odp",
  "rtf",
  "pages",
  "numbers",
  "key",
]);

const TEXT_SUFFIXES = new Set([
  "txt",
  "text",
  "md",
  "markdown",
  "html",
  "htm",
  "csv",
  "tsv",
  "json",
  "yaml",
  "yml",
  "xml",
  "log",
]);

const BADGE_ALIASES: Record<string, string> = {
  jpeg: "JPG",
  markdown: "MD",
  text: "TXT",
  tiff: "TIF",
  htm: "HTML",
  yaml: "YML",
};

const MIME_BADGES: Record<string, string> = {
  "application/pdf": "PDF",
  "image/jpeg": "JPG",
  "image/png": "PNG",
  "image/webp": "WEBP",
  "image/gif": "GIF",
  "image/heic": "HEIC",
  "image/heif": "HEIC",
  "image/tiff": "TIF",
  "image/avif": "AVIF",
  "image/svg+xml": "SVG",
  "application/msword": "DOC",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "DOCX",
  "application/vnd.ms-excel": "XLS",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "XLSX",
  "application/vnd.ms-powerpoint": "PPT",
  "application/vnd.openxmlformats-officedocument.presentationml.presentation": "PPTX",
  "application/rtf": "RTF",
  "text/rtf": "RTF",
  "text/markdown": "MD",
  "text/plain": "TXT",
  "text/html": "HTML",
  "text/csv": "CSV",
  "application/json": "JSON",
  "application/xml": "XML",
  "application/zip": "ZIP",
};

const KIND_FALLBACK_BADGE: Record<FileKind, string> = {
  pdf: "PDF",
  image: "IMG",
  document: "DOC",
  text: "TXT",
  other: "FILE",
};

const SHEETS = new Set(["XLS", "XLSX", "CSV", "TSV", "ODS"]);
const SLIDES = new Set(["PPT", "PPTX", "ODP"]);

/** Say a byte count the way a person would. */
export function sizeOf(bytes: number): string {
  if (bytes < 1000) return `${bytes} bytes`;
  if (bytes < 1_000_000) return `${Math.round(bytes / 1000)} kB`;
  return `${(bytes / 1_000_000).toFixed(1)} MB`;
}

/** Say whether the assistant can search inside a file. */
export function readingOf(file: LibraryFile): string {
  switch (file.text_status) {
    case "read":
      return "Read";
    case "partly_read":
      return file.pages ? `Read in part (${file.pages} pages)` : "Read in part";
    case "waiting":
      return "Waiting to be read";
    case "unreadable":
      return "Could not be read";
    default:
      return "Stored, not read";
  }
}

/** Return a compact status cue for rows whose reading is waiting, partial or failed. */
function readingAttentionOf(
  file: LibraryFile,
): { label: string; tone: "warn" | "danger" } | null {
  switch (file.text_status) {
    case "waiting":
      return { label: "Waiting", tone: "warn" };
    case "partly_read":
      return { label: "Partial", tone: "warn" };
    case "unreadable":
      return { label: "Unreadable", tone: "danger" };
    default:
      return null;
  }
}

/** Strip directories, control characters and storage keys from a stored filename. */
export function cleanFilename(raw: string, objectKey = ""): string {
  const trimmed = (raw || "").replace(CONTROL_RE, " ").trim();
  if (!trimmed) return "";
  if (objectKey && trimmed === objectKey && objectKey.includes("/")) return "";
  const parts = trimmed
    .split(/[/\\]+/)
    .map((part) => part.trim())
    .filter(Boolean);
  if (parts.length === 0) return "";
  const name = parts[parts.length - 1]!.replace(/\s+/g, " ");
  if (!name || STORAGE_KEY_RE.test(name)) return "";
  return name;
}

/** Return the lowercase file extension without its leading dot, if any. */
function extensionOf(filename: string): string {
  const dot = filename.lastIndexOf(".");
  if (dot <= 0 || dot === filename.length - 1) return "";
  return filename.slice(dot + 1).toLowerCase();
}

/** Classify a file into one of the five library kinds. */
export function kindOf(
  file: Pick<LibraryFile, "kind" | "mime" | "filename" | "key">,
): FileKind {
  if (file.kind && KIND_ORDER.includes(file.kind)) return file.kind;
  const media = (file.mime || "").split(";")[0]!.trim().toLowerCase();
  if (media === "application/pdf") return "pdf";
  if (media.startsWith("image/")) return "image";
  if (DOCUMENT_MIMES.has(media)) return "document";
  if (media.startsWith("text/") || TEXT_MIMES.has(media)) return "text";
  const ext = extensionOf(cleanFilename(file.filename, file.key));
  if (ext === "pdf") return "pdf";
  if (IMAGE_SUFFIXES.has(ext)) return "image";
  if (DOCUMENT_SUFFIXES.has(ext)) return "document";
  if (TEXT_SUFFIXES.has(ext)) return "text";
  return "other";
}

/** Pick the human-readable name to show for a file, never falling back to its storage key. */
export function displayNameOf(
  file: Pick<LibraryFile, "filename" | "key" | "kind" | "mime">,
): { text: string; untitled: boolean } {
  const cleaned = cleanFilename(file.filename, file.key);
  if (cleaned) return { text: cleaned, untitled: false };
  return { text: UNTITLED_LABEL[kindOf(file)], untitled: true };
}

/** Short uppercase format label shown on a row's type badge. */
export function formatBadgeOf(
  file: Pick<LibraryFile, "filename" | "key" | "kind" | "mime">,
): string {
  const cleaned = cleanFilename(file.filename, file.key);
  const ext = extensionOf(cleaned);
  if (ext) {
    if (BADGE_ALIASES[ext]) return BADGE_ALIASES[ext]!;
    if (/^[a-z0-9]{1,4}$/.test(ext)) return ext.toUpperCase();
  }
  const media = (file.mime || "").split(";")[0]!.trim().toLowerCase();
  if (MIME_BADGES[media]) return MIME_BADGES[media]!;
  return KIND_FALLBACK_BADGE[kindOf(file)];
}

/** Which icon stands for a file. */
export function markOf(file: Pick<LibraryFile, "filename" | "key" | "kind" | "mime">): FileMarkType {
  const format = formatBadgeOf(file);
  if (SHEETS.has(format)) return "sheet";
  if (SLIDES.has(format)) return "slides";
  return kindOf(file);
}

/**
 * Whether a file's description says more than its name.
 *
 * Files dropped on the Connect page get a description that only repeats
 * the file name; showing it adds nothing.
 */
export function describes(file: LibraryFile): boolean {
  const text = (file.description || "").trim();
  if (!text) return false;
  if (file.dropped) {
    if (text.startsWith("Jumpstart source file:")) return false;
    if (file.filename && text.endsWith(file.filename)) return false;
  }
  return true;
}

/** Say where a search found a file, when that is not its visible name. */
function matchHint(file: LibraryFile): string | null {
  if (file.match === "description") return "Matched in description";
  if (file.match === "tag") return "Matched in tags";
  if (file.match !== "text") return null;
  return file.match_page ? `Found in the file's text, page ${file.match_page}` : "Found in the file's text";
}

/** The address that sends the browser to a file's download. */
function hrefOf(file: LibraryFile): string {
  const key = file.key.split("/").map(encodeURIComponent).join("/");
  return `/api/files/${encodeURIComponent(file.space)}/${key}`;
}

/** The address of the small picture the server made of a file. */
function thumbnailOf(file: LibraryFile): string {
  return `/api/files/thumbnail?${new URLSearchParams({ space: file.space, key: file.key })}`;
}

/** Format an ISO timestamp as a readable local date and time for tooltips and details. */
function fullDateOf(iso: string): string {
  const parsed = readTime(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** Place a timestamp into a human calendar bucket for date grouping. */
export function dateBucketOf(
  iso: string,
  now: Date = new Date(),
): { id: string; label: string } {
  const date = readTime(iso);
  if (Number.isNaN(date.getTime())) return { id: "unknown", label: "Earlier" };
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const startOfDate = new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
  const dayDiff = Math.round((startOfToday - startOfDate) / 86_400_000);
  if (dayDiff <= 0) return { id: "today", label: "Today" };
  if (dayDiff === 1) return { id: "yesterday", label: "Yesterday" };
  if (dayDiff < 7) return { id: "week", label: "Last 7 days" };
  if (date.getFullYear() === now.getFullYear() && date.getMonth() === now.getMonth()) {
    return { id: "month", label: "Earlier this month" };
  }
  const monthId = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
  const label = date.toLocaleDateString(undefined, { month: "long", year: "numeric" });
  return { id: monthId, label };
}

/** Group a page of files by space, kind, date or not at all. */
export function groupFiles(
  files: LibraryFile[],
  groupBy: FileGroup,
  spaceOrder: string[],
  now: Date = new Date(),
): FileGroupSection[] {
  if (groupBy === "none") {
    return [{ id: "all", label: "", files }];
  }
  if (groupBy === "space") {
    const bySpace = new Map<string, LibraryFile[]>();
    for (const file of files) {
      const list = bySpace.get(file.space) ?? [];
      list.push(file);
      bySpace.set(file.space, list);
    }
    const ordered = [
      ...spaceOrder.filter((name) => bySpace.has(name)),
      ...Array.from(bySpace.keys()).filter((name) => !spaceOrder.includes(name)),
    ];
    return ordered.map((name) => ({
      id: `space:${name}`,
      label: name,
      space: name,
      files: bySpace.get(name)!,
    }));
  }
  if (groupBy === "kind") {
    const byKind = new Map<FileKind, LibraryFile[]>();
    for (const file of files) {
      const kind = kindOf(file);
      const list = byKind.get(kind) ?? [];
      list.push(file);
      byKind.set(kind, list);
    }
    return KIND_ORDER.filter((kind) => byKind.has(kind)).map((kind) => ({
      id: `kind:${kind}`,
      label: KIND_PLURAL[kind],
      kind,
      files: byKind.get(kind)!,
    }));
  }
  const byDate = new Map<string, FileGroupSection>();
  for (const file of files) {
    const bucket = dateBucketOf(file.added, now);
    let group = byDate.get(bucket.id);
    if (!group) {
      group = { id: `date:${bucket.id}`, label: bucket.label, files: [] };
      byDate.set(bucket.id, group);
    }
    group.files.push(file);
  }
  return Array.from(byDate.values());
}

/** How the server names a file when its tags change. */
function refOf(file: LibraryFile): string {
  return `${file.space}/file/${file.key}`;
}

/** Unique React key and DOM identifier suffix for a single file row. */
function rowKeyOf(file: LibraryFile): string {
  return `${file.space}/${file.key}`;
}

/** One file as a line of plain text; clicking it opens the preview panel. */
function FileRow({
  file,
  open,
  showSpace,
  showSize,
  inFolder,
  noteMatch,
  onToggle,
  selected,
  onSelect,
  onDrag,
}: {
  file: LibraryFile;
  open: boolean;
  showSpace: boolean;
  /** Say the size instead of the age, for a list sorted by size. */
  showSize: boolean;
  /** The file's folder, as seen from the folder that is open; null to hide it. */
  inFolder: string | null;
  noteMatch: string | null;
  onToggle: () => void;
  selected: boolean;
  onSelect?: () => void;
  onDrag: (event: React.DragEvent) => void;
}) {
  const name = displayNameOf(file);
  const attention = readingAttentionOf(file);

  /** Open the preview when clicking non-interactive space on the row. */
  function handleRowClick(event: React.MouseEvent<HTMLLIElement>) {
    if ((event.target as HTMLElement).closest("a, button, input, select")) return;
    onToggle();
  }

  return (
    <li
      className={`files-row ${open ? "files-row-open" : ""}`}
      draggable={Boolean(onSelect)}
      onDragStart={onDrag}
      onClick={handleRowClick}
    >
      {onSelect && (
        <input
          type="checkbox"
          className="files-pick"
          aria-label={`Select ${name.text}`}
          checked={selected}
          onChange={onSelect}
        />
      )}
      <FileMark
        type={markOf(file)}
        label={formatBadgeOf(file)}
        picture={file.thumbnail && kindOf(file) === "image" ? thumbnailOf(file) : null}
      />
      <button
        type="button"
        title={name.text}
        className={`files-name ${name.untitled ? "files-name-untitled" : ""}`}
        aria-expanded={open}
        aria-controls="file-preview"
        onClick={onToggle}
      >
        {name.text}
      </button>
      <TagLinks tags={file.tags} most={2} />
      <div className="files-row-meta">
        {noteMatch && <span>{noteMatch}</span>}
        {attention && <span className={`files-attention-${attention.tone}`}>{attention.label}</span>}
        {inFolder && (
          <span className="files-row-folder" title={file.folder?.path}>
            {inFolder}
          </span>
        )}
        {showSpace && <span>{file.space}</span>}
        {showSize ? (
          <span>{sizeOf(file.size)}</span>
        ) : (
          <time dateTime={file.added} title={fullDateOf(file.added)}>
            {relativeTime(file.added)}
          </time>
        )}
      </div>
    </li>
  );
}

/** The types the server lets a browser show in place. */
const SHOWN_IN_PLACE = new Set(["image/png", "image/jpeg", "image/gif", "image/webp", "image/avif"]);

interface ReadPage {
  page: number;
  pages: number;
  text: string;
}

/** The text Reef read from a file, one page at a time. */
function ReadText({ file, quiet = false }: { file: LibraryFile; quiet?: boolean }) {
  const [number, setNumber] = useState(file.match_page ?? 1);
  const [read, setRead] = useState<ReadPage | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let current = true;
    setFailed(false);
    const where = new URLSearchParams({ space: file.space, key: file.key, page: String(number) });
    apiGet<ReadPage>(`/api/files/text?${where}`)
      .then((found) => current && setRead(found))
      .catch(() => current && setFailed(true));
    return () => {
      current = false;
    };
  }, [file.space, file.key, number]);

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

/** The panel beside the list: what a file looks like or says, and its details. */
function FilePreview({
  file,
  onClose,
  onStep,
  onMove,
  mayWrite,
  onTags,
}: {
  file: LibraryFile;
  onClose: () => void;
  /** Go to the file above (-1) or below (1) in the list. */
  onStep: (by: number) => void;
  onMove?: () => void;
  mayWrite: boolean;
  /** The file's tags after a change. */
  onTags: (tags: string[]) => void;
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
          <button type="button" aria-label="Previous file" title="Previous file (↑)" onClick={() => onStep(-1)}>
            ↑
          </button>
          <button type="button" aria-label="Next file" title="Next file (↓)" onClick={() => onStep(1)}>
            ↓
          </button>
          <button type="button" aria-label="Close preview" title="Close (Esc)" onClick={onClose}>
            ✕
          </button>
        </span>
      </div>

      <div className="files-preview-body">
        {isImage && !picture && <p className="files-preview-none muted">No preview available.</p>}
        {picture && brokenImage !== rowKeyOf(file) && (
          <a href={hrefOf(file)} target="_blank" rel="noreferrer" className="files-preview-image">
            <img
              src={picture}
              alt={describes(file) ? file.description : name.text}
              onError={() => setBrokenImage(rowKeyOf(file))}
            />
          </a>
        )}
        {picture && brokenImage === rowKeyOf(file) && (
          <p className="files-preview-none muted">The picture could not be loaded.</p>
        )}
        {!isImage && <ReadText key={rowKeyOf(file)} file={file} quiet={Boolean(picture) && brokenImage !== rowKeyOf(file)} />}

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
        key={refOf(file)}
        thing={refOf(file)}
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

/**
 * Name a file's folder as seen from the folder that is open.
 *
 * Inside "House", a file in "House/Contracts" is marked "Contracts". A file
 * directly in the open folder gets no mark.
 */
export function folderSeenFrom(file: Pick<LibraryFile, "folder">, opened: string, openedPath: string): string | null {
  if (!file.folder || file.folder.id === opened) return null;
  const path = file.folder.path;
  return openedPath && path.startsWith(`${openedPath}/`) ? path.slice(openedPath.length + 1) : path;
}

/** The `/app/files` library view. */
export default function Files() {
  // The chosen space and folder live in the address, so the sidebar's
  // folder links, the back button and a shared link all agree with the page.
  const [params, setParams] = useSearchParams();
  const space = params.get("space") ?? "";
  const folder = params.get("folder") ?? "";
  const { spaces: folderSpaces, failed: foldersFailed } = useFolders(true);
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [moveKeys, setMoveKeys] = useState<string[] | null>(null);
  const [tagging, setTagging] = useState(false);
  const [query, setQuery] = useState(params.get("q") ?? "");
  const [kind, setKind] = useState<FileKind | "">("");
  const [sort, setSort] = useState<FileSort>("newest");
  const [groupChoice, setGroupChoice] = useState<FileGroup | null>(null);
  const [listing, setListing] = useState<Listing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [previewKey, setPreviewKey] = useState<string | null>(null);
  const [collapsedGroups, setCollapsedGroups] = useState<Set<string>>(() => new Set());

  /** Ask the server for one page matching the active filters and sort order. */
  function fetchPage(offset: number): Promise<Listing> {
    const params = new URLSearchParams({
      limit: String(PAGE),
      offset: String(offset),
      sort,
    });
    if (query.trim()) params.set("q", query.trim());
    if (space) params.set("space", space);
    if (kind) params.set("kind", kind);
    if (folder) {
      params.set("folder", folder);
      // A folder shows what is in its subfolders too, as its count says.
      if (folder !== "unsorted") params.set("subfolders", "true");
    }
    return apiGet<Listing>(`/api/files?${params}`);
  }

  // Counts requests, so an answer to an older search is dropped.
  const search = useRef(0);
  const prevQuery = useRef(query);

  useEffect(() => {
    let stale = false;
    search.current += 1;
    setSelected(new Set());
    setMoveKeys(null);
    setTagging(false);
    const queryChanged = prevQuery.current !== query;
    prevQuery.current = query;
    setLoading(true);
    // Typing pauses briefly before querying; filter and sort clicks run at once.
    const delay = queryChanged ? 200 : 0;
    const timer = setTimeout(() => {
      fetchPage(0)
        .then((found) => {
          if (stale) return;
          setListing(found);
          setError(null);
          setLoading(false);
        })
        .catch((problem) => {
          if (stale) return;
          setError(problem instanceof ApiError ? problem.message : "Could not load your files.");
          setLoading(false);
        });
    }, delay);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [query, space, kind, sort, folder, revision]);

  // A file dropped on a folder above the list changes this list too.
  useEffect(() => {
    const reload = () => setRevision((value) => value + 1);
    window.addEventListener(FOLDERS_CHANGED, reload);
    return () => window.removeEventListener(FOLDERS_CHANGED, reload);
  }, []);

  /** Navigate without retaining a hidden selection. */
  function chooseFolder(alias: string, id: string) {
    const next: Record<string, string> = {};
    if (alias) next.space = alias;
    if (id) next.folder = id;
    setParams(next);
    setSelected(new Set());
    setMoveKeys(null);
  }

  /** Refresh both the tree counts and file list after a successful change. */
  async function change(action: () => Promise<unknown>) {
    if (busy) return;
    setBusy(true);
    try {
      await action();
      setSelected(new Set()); setMoveKeys(null); setError(null);
      announceFoldersChanged();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Could not change folders.");
    } finally { setBusy(false); }
  }

  /** Move files by their immutable storage keys. */
  async function moveFiles(keys: string[], id: string | null) {
    await change(() => apiSend("POST", "/api/files/move", { keys, folder_id: id }));
  }

  /**
   * Put changed tags in the list as it stands, so no file moves or goes.
   *
   * A file that lost a tag may no longer match a search. The next page is
   * counted from the files that do, so then the list loads again.
   */
  function showTags(tagged: Tagged[]) {
    const now = new Map(tagged.map((each) => [each.ref, each.tags]));
    const lost = listing?.files.some((file) => {
      const tags = now.get(refOf(file));
      return tags && file.tags?.some((tag) => !tags.includes(tag));
    });
    if (lost && query.trim()) setRevision((value) => value + 1);
    setListing(
      (shown) =>
        shown && {
          ...shown,
          files: shown.files.map((file) => ({ ...file, tags: now.get(refOf(file)) ?? file.tags })),
        },
    );
  }

  /** Load the next page and append unseen rows without duplicating shifted entries. */
  async function showMore() {
    if (!listing) return;
    setLoadingMore(true);
    try {
      const asked = search.current;
      const next = await fetchPage(listing.files.length);
      if (asked !== search.current) return;
      // A file stored since the first page shifts the rows by one, so the
      // next page can repeat a row already shown.
      const shown = new Set(listing.files.map(rowKeyOf));
      const fresh = next.files.filter((file) => !shown.has(rowKeyOf(file)));
      // The rows as they are now: their tags may have changed meanwhile.
      setListing((now) => ({ ...next, files: [...(now?.files ?? []), ...fresh] }));
      setError(null);
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : "Could not load more files.");
    } finally {
      setLoadingMore(false);
    }
  }

  /** Open the preview for one file, or close it when it is already open. */
  function toggleRow(key: string) {
    setPreviewKey((previous) => (previous === key ? null : key));
  }

  /** Toggle whether one section group is folded. */
  function toggleGroup(id: string) {
    setCollapsedGroups((previous) => {
      const next = new Set(previous);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  /** Switch the active grouping and unfold all groups. */
  function chooseGroup(next: FileGroup) {
    setGroupChoice(next);
    setCollapsedGroups(new Set());
  }

  /** Drop the search and the filters. An open folder stays open. */
  function clearFilters() {
    setQuery("");
    setKind("");
    if (!inOneFolder && space) chooseFolder("", folder);
    setSelected(new Set());
  }

  // "Not in a folder" is not a place in one space, so it goes together with a space filter.
  const inOneFolder = folder !== "" && folder !== "unsorted";
  const spaces = listing?.spaces ?? [];
  const hasMultipleSpaces = spaces.length > 1;
  const canGroupBySpace = hasMultipleSpaces && space === "";
  // Dates only make tidy groups while the files are in the order of their dates.
  const usualGroup: FileGroup = sort === "newest" || sort === "oldest" ? "date" : "none";
  const effectiveGroup: FileGroup =
    groupChoice === null || (groupChoice === "space" && !canGroupBySpace) ? usualGroup : groupChoice;

  /** Add up the counts the server gave for the types, or for the spaces. */
  const totalOf = (counts?: Record<string, number>) =>
    counts && Object.values(counts).reduce((sum, count) => sum + count, 0);
  const spaceCounts = listing?.space_counts;
  const kindCounts = listing?.kind_counts;
  const visibleKinds = KIND_ORDER.filter(
    (entry) => (kindCounts?.[entry] ?? 0) > 0 || kind === entry,
  );

  const filtering = query.trim() !== "" || kind !== "" || (space !== "" && !inOneFolder);

  const groups = useMemo(
    () => (listing ? groupFiles(listing.files, effectiveGroup, spaces) : []),
    [listing, effectiveGroup, spaces],
  );

  const allCollapsed =
    groups.length > 1 && groups.every((group) => collapsedGroups.has(group.id));

  /** Fold or unfold every visible group at once. */
  function toggleAllGroups() {
    if (allCollapsed) {
      setCollapsedGroups(new Set());
    } else {
      setCollapsedGroups(new Set(groups.map((group) => group.id)));
    }
  }

  // The files on screen, top to bottom, so the arrow keys can walk them.
  const shownFiles = groups.flatMap((group) =>
    effectiveGroup !== "none" && collapsedGroups.has(group.id) ? [] : group.files,
  );
  const chosen = (listing?.files ?? []).filter((file) => selected.has(file.key));
  const nothingChosen = chosen.length === 0;
  useEffect(() => {
    if (nothingChosen) setTagging(false);
  }, [nothingChosen]);
  const mayChange = (file: LibraryFile) =>
    folderSpaces.some((item) => item.space === file.space && item.writable);
  const previewed = shownFiles.find((file) => rowKeyOf(file) === previewKey) ?? null;

  /** Preview the file above or below the one that is open. */
  function stepPreview(by: number) {
    const at = shownFiles.findIndex((file) => rowKeyOf(file) === previewKey);
    const next = shownFiles[at + by];
    if (at >= 0 && next) setPreviewKey(rowKeyOf(next));
  }
  const stepRef = useRef(stepPreview);
  stepRef.current = stepPreview;
  const previewing = previewed !== null;

  useEffect(() => {
    if (!previewing) return;
    /** Arrow keys walk the files and Escape closes, unless a field has the keys. */
    function onKey(event: KeyboardEvent) {
      const target = event.target as Partial<HTMLElement> | null;
      if (target?.closest?.("input, select, textarea, .files-preview-text")) return;
      if (event.key === "Escape") setPreviewKey(null);
      else if (event.key === "ArrowDown") stepRef.current(1);
      else if (event.key === "ArrowUp") stepRef.current(-1);
      else return;
      event.preventDefault();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [previewing]);

  const openedPath =
    folderSpaces.flatMap((item) => item.folders).find((entry) => entry.id === folder)?.path ?? "";
  // A folder holds artifacts too. They have no file type, so a type hides them.
  const { artifacts, error: artifactsError } = useArtifacts(folder !== "");
  const artifactsHere =
    folder && !kind
      ? inFolder(artifacts ?? [], space, folder, openedPath).filter((item) => matchesWords(item, query))
      : [];
  const showSpaceOnRows = hasMultipleSpaces && space === "" && effectiveGroup !== "space";

  return (
    <div
      className={`files-page ${previewing ? "files-previewing" : ""} ${selected.size > 0 ? "files-picking" : ""}`}
    >
      <FileFolders
        what="files"
        spaces={folderSpaces}
        space={space}
        folder={folder}
        choose={chooseFolder}
        run={change}
        busy={busy}
        shown={listing && listing.total}
      />
      {foldersFailed && <div className="notice">Could not load folders.</div>}
      {tagging && chosen.length > 0 && (
        <TagMany
          what="file"
          things={chosen.map(refOf)}
          spaces={[...new Set(chosen.map((file) => file.space))]}
          onDone={(tagged) => {
            showTags(tagged);
            setSelected(new Set());
            setTagging(false);
          }}
          onCancel={() => setTagging(false)}
        />
      )}
      {selected.size > 0 && !moveKeys && !tagging && (
        <div className="files-move">
          <span>
            {selected.size} {selected.size === 1 ? "file" : "files"} selected
          </span>
          <button type="button" className="primary" disabled={busy} onClick={() => setMoveKeys([...selected])}>
            Move to…
          </button>
          <button type="button" disabled={busy} onClick={() => setTagging(true)}>
            Tag…
          </button>
          <button type="button" onClick={() => setSelected(new Set())}>
            Clear
          </button>
        </div>
      )}
      {moveKeys && (
        <MoveTo
          what="file"
          count={moveKeys.length}
          spaces={folderSpaces.filter(
            (item) =>
              item.writable &&
              moveKeys.every((key) => listing?.files.find((file) => file.key === key)?.space === item.space),
          )}
          busy={busy}
          onMove={(id) => void moveFiles(moveKeys, id)}
          onCancel={() => setMoveKeys(null)}
        />
      )}
      <ListToolbar
        what="files"
        query={query}
        search={setQuery}
        type={
          visibleKinds.length > 1 || kind !== ""
            ? {
                value: kind,
                choices: [
                  { value: "", label: "All types", count: totalOf(kindCounts) },
                  ...visibleKinds.map((entry) => ({
                    value: entry,
                    label: KIND_PLURAL[entry],
                    count: kindCounts?.[entry],
                  })),
                ],
                choose: (value) => setKind(value as FileKind | ""),
              }
            : undefined
        }
        space={
          hasMultipleSpaces
            ? {
                value: space,
                choices: [
                  { value: "", label: "All spaces", count: totalOf(spaceCounts) },
                  ...spaces.map((name) => ({ value: name, label: name, count: spaceCounts?.[name] })),
                ],
                choose: (name) => chooseFolder(name, inOneFolder ? "" : folder),
              }
            : undefined
        }
        sort={{ value: sort, choices: SORT_OPTIONS, choose: (value) => setSort(value as FileSort) }}
        group={{
          value: effectiveGroup,
          choices: [
            { value: "date", label: "Date" },
            ...(canGroupBySpace ? [{ value: "space", label: "Space" }] : []),
            { value: "kind", label: "Type" },
            { value: "none", label: "Nothing" },
          ],
          choose: (value) => chooseGroup(value as FileGroup),
        }}
        folding={
          groups.length > 1 ? { folded: allCollapsed, toggle: toggleAllGroups } : undefined
        }
        clear={filtering ? clearFilters : undefined}
      />

      {error && (
        <div role="alert" className="notice">
          {error}
        </div>
      )}

      {!listing && !error && loading && (
        <p role="status" className="muted">
          Loading files…
        </p>
      )}

      {folder && artifactsError && <div className="notice">{artifactsError}</div>}
      {artifactsHere.length > 0 && (
        <section className="files-artifacts" aria-label="Artifacts in this folder">
          <h2>
            Artifacts <span className="list-total">{artifactsHere.length}</span>
          </h2>
          <ArtifactRows
            artifacts={artifactsHere}
            showSpace={space === ""}
            folderMark={(item) => folderSeenFrom(item, folder, openedPath)}
          />
        </section>
      )}

      {listing && listing.files.length === 0 && artifactsHere.length === 0 && (
        <div className="files-empty">
          {filtering ? (
            <p>No files match.</p>
          ) : folder ? (
            <p>Nothing here yet.</p>
          ) : (
            <p>
              No files yet. Add some on the <Link to="/connect">Connect</Link> page, or ask your
              assistant to store one.
            </p>
          )}
        </div>
      )}

      {listing && listing.files.length > 0 && (
        <div className={`files-body ${loading ? "files-body-loading" : ""}`} aria-busy={loading}>
          {groups.map((group) => {
            const collapsed = effectiveGroup !== "none" && collapsedGroups.has(group.id);
            return (
              <ListGroup
                key={group.id}
                label={group.label}
                folded={collapsed}
                toggle={() => toggleGroup(group.id)}
                aside={
                  group.space && (
                    <Link to={`/s/${encodeURIComponent(group.space)}`} className="list-group-link">
                      Open space
                    </Link>
                  )
                }
              >
                <ul className="files-list">
                  {group.files.map((file) => {
                    const key = rowKeyOf(file);
                    return (
                      <FileRow
                        key={key}
                        file={file}
                        open={previewKey === key}
                        showSpace={showSpaceOnRows}
                        showSize={sort === "largest"}
                        inFolder={folderSeenFrom(file, folder, openedPath)}
                        noteMatch={matchHint(file)}
                        onToggle={() => toggleRow(key)}
                        selected={selected.has(file.key)}
                        onSelect={mayChange(file) && !busy ? () => setSelected((previous) => {
                          const next = new Set(previous);
                          if (next.has(file.key)) next.delete(file.key); else next.add(file.key);
                          return next;
                        }) : undefined}
                        onDrag={(event) => event.dataTransfer.setData("application/reef-files", JSON.stringify(selected.has(file.key) ? [...selected] : [file.key]))}
                      />
                    );
                  })}
                </ul>
              </ListGroup>
            );
          })}

          {listing.files.length < listing.total && (
            <div className="files-foot">
              <span className="files-foot-count muted">
                Showing {listing.files.length} of {listing.total} files
              </span>
              <button type="button" onClick={showMore} disabled={loadingMore}>
                {loadingMore ? "Loading…" : "Show more"}
              </button>
            </div>
          )}
        </div>
      )}

      {previewed && (
        <FilePreview
          file={previewed}
          onClose={() => setPreviewKey(null)}
          onStep={stepPreview}
          onMove={mayChange(previewed) && !busy ? () => { setTagging(false); setMoveKeys([previewed.key]); } : undefined}
          mayWrite={mayChange(previewed)}
          onTags={(tags) => showTags([{ ref: refOf(previewed), tags }])}
        />
      )}
    </div>
  );
}
