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
import { MoveTo } from "../components/MoveTo";
import { inFolder, matchesWords, useArtifacts } from "../useArtifacts";
import { FileFolders } from "./FileFolders";
import { FOLDERS_CHANGED, announceFoldersChanged, useFolders } from "../useFolders";
import { relativeTime } from "../relativeTime";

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
  /** Where a search found the file; absent or null without a search. */
  /** True when the server holds a small picture of the file. */
  thumbnail?: boolean;
  match?: "name" | "description" | "text" | null;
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
  { value: "name", label: "Name (A–Z)" },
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
  const parsed = new Date(iso);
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
  const date = new Date(iso);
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

/** Unique React key and DOM identifier suffix for a single file row. */
function rowKeyOf(file: LibraryFile): string {
  return `${file.space}/${file.key}`;
}

/** Fold chevron shared by groups and file detail disclosures. */
function Chevron({ open }: { open: boolean }) {
  return (
    <svg
      className={`files-chevron ${open ? "files-chevron-open" : ""}`}
      width="12"
      height="12"
      viewBox="0 0 12 12"
      aria-hidden="true"
    >
      <path d="M4.5 2.5 8 6l-3.5 3.5" />
    </svg>
  );
}

/** Small geometric icon representing a coarse file kind. */
function KindIcon({ kind }: { kind: FileKind }) {
  switch (kind) {
    case "pdf":
      return (
        <svg className="files-kind-icon" width="13" height="13" viewBox="0 0 16 16" aria-hidden="true">
          <path d="M9.5 2H4.25A1.25 1.25 0 0 0 3 3.25v9.5A1.25 1.25 0 0 0 4.25 14h7.5A1.25 1.25 0 0 0 13 12.75V5.5L9.5 2Z" />
          <path d="M9.5 2v3.5H13" />
          <path d="M5.5 9.5h5M5.5 11.75h3" />
        </svg>
      );
    case "image":
      return (
        <svg className="files-kind-icon" width="13" height="13" viewBox="0 0 16 16" aria-hidden="true">
          <rect x="2.25" y="2.75" width="11.5" height="10.5" rx="1.5" />
          <circle cx="6" cy="6.25" r="1.1" />
          <path d="M2.5 11.25 6 8l2.5 2.25L10.75 8.5 13.5 11.25" />
        </svg>
      );
    case "document":
      return (
        <svg className="files-kind-icon" width="13" height="13" viewBox="0 0 16 16" aria-hidden="true">
          <rect x="2.5" y="2.25" width="11" height="11.5" rx="1.5" />
          <path d="M5.25 5.75h5.5M5.25 8.25h5.5M5.25 10.75h3.5" />
        </svg>
      );
    case "text":
      return (
        <svg className="files-kind-icon" width="13" height="13" viewBox="0 0 16 16" aria-hidden="true">
          <path d="M3 4.5h10M3 8h10M3 11.5h6.5" />
        </svg>
      );
    default:
      return (
        <svg className="files-kind-icon" width="13" height="13" viewBox="0 0 16 16" aria-hidden="true">
          <path d="M9.5 2H4.25A1.25 1.25 0 0 0 3 3.25v9.5A1.25 1.25 0 0 0 4.25 14h7.5A1.25 1.25 0 0 0 13 12.75V5.5L9.5 2Z" />
          <path d="M9.5 2v3.5H13" />
        </svg>
      );
  }
}

/** One compact file row; clicking it opens the preview panel. */
function FileRow({
  file,
  open,
  showSpace,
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
  /** The file's folder, as seen from the folder that is open; null to hide it. */
  inFolder: string | null;
  noteMatch: string | null;
  onToggle: () => void;
  selected: boolean;
  onSelect?: () => void;
  onDrag: (event: React.DragEvent) => void;
}) {
  const kind = kindOf(file);
  const name = displayNameOf(file);
  const badge = formatBadgeOf(file);
  const attention = readingAttentionOf(file);

  /** Open the preview when clicking non-interactive space on the row. */
  function handleRowClick(event: React.MouseEvent<HTMLDivElement>) {
    if ((event.target as HTMLElement).closest("a, button, input, select")) return;
    onToggle();
  }

  return (
    <li className={`files-item ${open ? "files-item-open" : ""}`} draggable={Boolean(onSelect)} onDragStart={onDrag}>
      <div className={`files-row ${onSelect ? "files-row-pick" : ""}`} onClick={handleRowClick}>
        {onSelect && (
          <input
            type="checkbox"
            className="files-pick"
            aria-label={`Select ${name.text}`}
            checked={selected}
            onChange={onSelect}
          />
        )}
        <span className={`files-badge files-badge-${kind}`} aria-hidden="true">
          {badge}
        </span>

        <div className="files-row-main">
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
          {file.engram && (
            <Link
              to={`/s/${encodeURIComponent(file.space)}/engram/${file.engram.path}`}
              className="files-engram-chip"
              title={`Engram: ${file.engram.title}`}
            >
              {file.engram.title}
            </Link>
          )}
          {noteMatch && <span className="files-match-hint">{noteMatch}</span>}
        </div>

        <div className="files-row-meta">
          {showSpace && <span className="files-space-chip">{file.space}</span>}
          {inFolder && (
            <span className="files-space-chip files-folder-chip" title={file.folder?.path}>
              {inFolder}
            </span>
          )}
          {attention && (
            <span className={`files-status-chip files-status-${attention.tone}`}>
              {attention.label}
            </span>
          )}
          <span className="files-size">{sizeOf(file.size)}</span>
          <time className="files-when" dateTime={file.added} title={fullDateOf(file.added)}>
            {relativeTime(file.added)}
          </time>
        </div>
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
}: {
  file: LibraryFile;
  onClose: () => void;
  /** Go to the file above (-1) or below (1) in the list. */
  onStep: (by: number) => void;
  onMove?: () => void;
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
        <span className={`files-badge files-badge-${kind}`} aria-hidden="true">
          {formatBadgeOf(file)}
        </span>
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
        <span className="files-detail-folder">Folder: {file.folder?.path ?? "Unsorted"}</span>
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
  const [query, setQuery] = useState("");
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

  // A file dropped on a folder in the sidebar changes this list too.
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
      setListing({ ...next, files: [...listing.files, ...fresh] });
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

  /** Reset search text, space filter and kind filter. */
  function clearFilters() {
    setQuery("");
    setKind("");
    setParams({});
    setSelected(new Set());
  }

  const spaces = listing?.spaces ?? [];
  const hasMultipleSpaces = spaces.length > 1;
  const canGroupBySpace = hasMultipleSpaces && space === "";
  const effectiveGroup: FileGroup =
    groupChoice === null
      ? canGroupBySpace
        ? "space"
        : "kind"
      : groupChoice === "space" && !canGroupBySpace
        ? "kind"
        : groupChoice;

  const groupChoices: ReadonlyArray<{ value: FileGroup; label: string }> = canGroupBySpace
    ? [
        { value: "space", label: "Space" },
        { value: "kind", label: "Type" },
        { value: "date", label: "Date" },
        { value: "none", label: "None" },
      ]
    : [
        { value: "kind", label: "Type" },
        { value: "date", label: "Date" },
        { value: "none", label: "None" },
      ];

  const spaceCounts = listing?.space_counts;
  const allSpacesCount = spaceCounts
    ? Object.values(spaceCounts).reduce((sum, count) => sum + count, 0)
    : (listing?.total ?? 0);

  const kindCounts = listing?.kind_counts;
  const allKindsCount = kindCounts
    ? Object.values(kindCounts).reduce((sum, count) => sum + count, 0)
    : (listing?.total ?? 0);

  const visibleKinds = KIND_ORDER.filter(
    (entry) => (kindCounts?.[entry] ?? 0) > 0 || kind === entry,
  );
  const showKindBar = visibleKinds.length > 1 || kind !== "";

  const filtering = query.trim() !== "" || space !== "" || kind !== "" || folder !== "";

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
    <div className={`files-page ${previewing ? "files-previewing" : ""}`}>
      <div className="files-head">
        <div>
          <h1>Files</h1>
          <p className="muted">
            Stored files across your spaces. Click a file to preview it.
          </p>
        </div>
        {listing && (
          <div className="files-summary" aria-live="polite">
            <span>
              {listing.total} {listing.total === 1 ? "file" : "files"}
            </span>
            {artifactsHere.length > 0 && (
              <span>
                {" "}
                · {artifactsHere.length} {artifactsHere.length === 1 ? "artifact" : "artifacts"}
              </span>
            )}
            {hasMultipleSpaces && space === "" && (
              <span> · {spaces.length} spaces</span>
            )}
          </div>
        )}
      </div>

      <FileFolders what="files" spaces={folderSpaces} space={space} folder={folder} choose={chooseFolder} run={change} busy={busy} />
      {foldersFailed && <div className="notice">Could not load folders.</div>}
      {selected.size > 0 && !moveKeys && (
        <div className="files-move">
          <span>
            {selected.size} {selected.size === 1 ? "file" : "files"} selected
          </span>
          <button type="button" className="primary" disabled={busy} onClick={() => setMoveKeys([...selected])}>
            Move to…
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
      <div className="files-toolbar">
        {hasMultipleSpaces && (
          <div className="files-chips" role="group" aria-label="Filter by space">
            <button
              type="button"
              className={`files-chip ${space === "" ? "files-chip-active" : ""}`}
              aria-pressed={space === ""}
              onClick={() => chooseFolder("", "")}
            >
              <span>All spaces</span>
              {spaceCounts && <span className="files-chip-count">{allSpacesCount}</span>}
            </button>
            {spaces.map((name) => (
              <button
                key={name}
                type="button"
                className={`files-chip ${space === name ? "files-chip-active" : ""}`}
                aria-pressed={space === name}
                onClick={() => chooseFolder(name, "")}
              >
                <span>{name}</span>
                {spaceCounts && <span className="files-chip-count">{spaceCounts[name] ?? 0}</span>}
              </button>
            ))}
          </div>
        )}

        <div className="files-controls">
          <div className="files-search">
            <svg
              className="files-search-icon"
              width="14"
              height="14"
              viewBox="0 0 16 16"
              aria-hidden="true"
            >
              <circle cx="7" cy="7" r="4.75" />
              <path d="m10.75 10.75 3 3" />
            </svg>
            <input
              type="search"
              aria-label="Search files"
              placeholder="Search names and descriptions"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
            {query && (
              <button
                type="button"
                className="files-search-clear"
                aria-label="Clear search"
                onClick={() => setQuery("")}
              >
                ×
              </button>
            )}
          </div>

          <div className="files-control-pair">
            <select
              className="files-sort"
              aria-label="Sort files"
              value={sort}
              onChange={(event) => setSort(event.target.value as FileSort)}
            >
              {SORT_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>

            <div className="segview files-group-seg" role="group" aria-label="Group files by">
              {groupChoices.map((option) => (
                <button
                  key={option.value}
                  type="button"
                  className={`seg ${effectiveGroup === option.value ? "seg-active" : ""}`}
                  aria-pressed={effectiveGroup === option.value}
                  onClick={() => chooseGroup(option.value)}
                >
                  {option.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {(showKindBar || filtering || (groups.length > 1 && effectiveGroup !== "none")) && (
          <div className="files-subbar">
            {showKindBar && (
              <div className="files-chips" role="group" aria-label="Filter by type">
                <button
                  type="button"
                  className={`files-chip files-chip-sm ${kind === "" ? "files-chip-active" : ""}`}
                  aria-pressed={kind === ""}
                  onClick={() => setKind("")}
                >
                  <span>All types</span>
                  {kindCounts && <span className="files-chip-count">{allKindsCount}</span>}
                </button>
                {visibleKinds.map((entry) => (
                  <button
                    key={entry}
                    type="button"
                    className={`files-chip files-chip-sm ${kind === entry ? "files-chip-active" : ""}`}
                    aria-pressed={kind === entry}
                    onClick={() => setKind(entry)}
                  >
                    <KindIcon kind={entry} />
                    <span>{KIND_PLURAL[entry]}</span>
                    {kindCounts && (
                      <span className="files-chip-count">{kindCounts[entry] ?? 0}</span>
                    )}
                  </button>
                ))}
              </div>
            )}

            <div className="files-subbar-actions">
              {filtering && (
                <button type="button" className="files-clear" onClick={clearFilters}>
                  Clear filters
                </button>
              )}
              {groups.length > 1 && effectiveGroup !== "none" && (
                <button type="button" className="files-clear" onClick={toggleAllGroups}>
                  {allCollapsed ? "Expand all" : "Collapse all"}
                </button>
              )}
            </div>
          </div>
        )}
      </div>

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
          <h2>Artifacts</h2>
          <ArtifactRows
            artifacts={artifactsHere}
            showSpace={space === ""}
            folderMark={(item) => folderSeenFrom(item, folder, openedPath)}
          />
        </section>
      )}

      {listing && listing.files.length === 0 && artifactsHere.length === 0 && (
        <div className="empty-card files-empty">
          {filtering ? (
            <>
              <p>No files match.</p>
              <button type="button" onClick={clearFilters}>
                Clear filters
              </button>
            </>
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
            const listId = `files-group-${group.id.replace(/[^a-zA-Z0-9_-]/g, "-")}`;
            return (
              <section key={group.id} className="files-group">
                {effectiveGroup !== "none" && (
                  <div className={`files-group-head ${collapsed ? "files-group-head-collapsed" : ""}`}>
                    <button
                      type="button"
                      className="files-group-toggle"
                      aria-expanded={!collapsed}
                      aria-controls={listId}
                      onClick={() => toggleGroup(group.id)}
                    >
                      <Chevron open={!collapsed} />
                      {group.kind && <KindIcon kind={group.kind} />}
                      <span className="files-group-title">{group.label}</span>
                    </button>
                    <div className="files-group-meta">
                      <span className="files-group-count">
                        {group.files.length} {group.files.length === 1 ? "file" : "files"}
                      </span>
                      {group.space && (
                        <Link
                          to={`/s/${encodeURIComponent(group.space)}`}
                          className="files-group-link"
                        >
                          Open space
                        </Link>
                      )}
                    </div>
                  </div>
                )}

                {!collapsed && (
                  <ul id={listId} className="files-list">
                    {group.files.map((file) => {
                      const key = rowKeyOf(file);
                      return (
                        <FileRow
                          key={key}
                          file={file}
                          open={previewKey === key}
                          showSpace={showSpaceOnRows}
                          inFolder={folderSeenFrom(file, folder, openedPath)}
                          noteMatch={matchHint(file)}
                          onToggle={() => toggleRow(key)}
                          selected={selected.has(file.key)}
                          onSelect={folderSpaces.some((item) => item.space === file.space && item.writable) && !busy ? () => setSelected((previous) => {
                            const next = new Set(previous);
                            if (next.has(file.key)) next.delete(file.key); else next.add(file.key);
                            return next;
                          }) : undefined}
                          onDrag={(event) => event.dataTransfer.setData("application/reef-files", JSON.stringify(selected.has(file.key) ? [...selected] : [file.key]))}
                        />
                      );
                    })}
                  </ul>
                )}
              </section>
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
          onMove={folderSpaces.some((item) => item.space === previewed.space && item.writable) && !busy ? () => setMoveKeys([previewed.key]) : undefined}
        />
      )}
    </div>
  );
}
