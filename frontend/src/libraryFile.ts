/** A stored file as the server describes it, and what the app calls it. */

import type { FileMarkType } from "./components/FileMark";
import { readTime } from "./relativeTime";

export type FileKind = "pdf" | "image" | "document" | "text" | "other";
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
  /** True when the server holds a small picture of the file. */
  thumbnail?: boolean;
}

const KIND_ORDER: readonly FileKind[] = ["pdf", "image", "document", "text", "other"];

export const KIND_SINGULAR: Record<FileKind, string> = {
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
export function readingAttentionOf(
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
 * A file added without a description gets its name for one, and files dropped
 * on the Connect page something close to it; showing that adds nothing.
 */
export function describes(file: LibraryFile): boolean {
  const text = (file.description || "").trim();
  if (!text || text === file.filename) return false;
  if (file.dropped) {
    if (text.startsWith("Jumpstart source file:")) return false;
    if (file.filename && text.endsWith(file.filename)) return false;
  }
  return true;
}

/** The address that sends the browser to a file's download. */
export function hrefOf(file: LibraryFile): string {
  const key = file.key.split("/").map(encodeURIComponent).join("/");
  return `/api/files/${encodeURIComponent(file.space)}/${key}`;
}

/** The address of the small picture the server made of a file. */
export function thumbnailOf(file: LibraryFile): string {
  return `/api/files/thumbnail?${new URLSearchParams({ space: file.space, key: file.key })}`;
}

/** Format an ISO timestamp as a readable local date and time for tooltips and details. */
export function fullDateOf(iso: string): string {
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

/** How the server names a file when its tags change. */
export function fileRef(file: Pick<LibraryFile, "space" | "key">): string {
  return `${file.space}/file/${file.key}`;
}
