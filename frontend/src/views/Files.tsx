/**
 * The file library: every stored file the person can see, in one list.
 *
 * Files live in spaces, so the list covers the person's own space and the
 * shared ones alike. A file does not record who added it, so the page
 * cannot offer "added by me"; the space filter is the nearest honest cut.
 */

import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, apiGet } from "../api";

export interface LibraryFile {
  space: string;
  key: string;
  filename: string;
  mime: string;
  size: number;
  description: string;
  added: string;
  text_status: string;
  pages: number | null;
  engram: { path: string; title: string } | null;
  dropped: boolean;
}

interface Listing {
  total: number;
  spaces: string[];
  files: LibraryFile[];
}

const PAGE = 50;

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

/**
 * Whether a file's description says more than its name.
 *
 * Files dropped on the Connect page get a description that only repeats
 * the file name; showing it would double every row.
 */
function describes(file: LibraryFile): boolean {
  if (!file.description) return false;
  return !(file.dropped && file.description.endsWith(file.filename));
}

/** The address that sends the browser to a file's download. */
function hrefOf(file: LibraryFile): string {
  const key = file.key.split("/").map(encodeURIComponent).join("/");
  return `/api/files/${encodeURIComponent(file.space)}/${key}`;
}

export default function Files() {
  const [query, setQuery] = useState("");
  const [space, setSpace] = useState("");
  const [listing, setListing] = useState<Listing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);

  /** Ask for one page of the current search. */
  function fetchPage(offset: number): Promise<Listing> {
    const params = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
    if (query.trim()) params.set("q", query.trim());
    if (space) params.set("space", space);
    return apiGet<Listing>(`/api/files?${params}`);
  }

  // Counts searches, so an answer to an older one is dropped.
  const search = useRef(0);

  useEffect(() => {
    let stale = false;
    search.current += 1;
    // Typing fires this on every key; wait for a pause before asking.
    const timer = setTimeout(() => {
      fetchPage(0)
        .then((found) => {
          if (stale) return;
          setListing(found);
          setError(null);
        })
        .catch((problem) => {
          if (stale) return;
          setError(problem instanceof ApiError ? problem.message : "could not load your files");
        });
    }, 200);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [query, space]);

  async function showMore() {
    if (!listing) return;
    setLoadingMore(true);
    try {
      const asked = search.current;
      const next = await fetchPage(listing.files.length);
      if (asked !== search.current) return;
      // A file stored since the first page shifts the rows by one, so the
      // next page can repeat a row already shown.
      const shown = new Set(listing.files.map((file) => `${file.space}/${file.key}`));
      const fresh = next.files.filter((file) => !shown.has(`${file.space}/${file.key}`));
      setListing({ ...next, files: [...listing.files, ...fresh] });
      setError(null);
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : "could not load more files");
    } finally {
      setLoadingMore(false);
    }
  }

  const searching = query.trim() !== "" || space !== "";

  return (
    <div>
      <div className="export-head">
        <h1>Files</h1>
        <p className="muted">
          Every file stored in your spaces. Your assistant can find them and hand you a link.
        </p>
      </div>

      <div className="files-filters">
        <input
          type="search"
          aria-label="Search files"
          placeholder="Search by name or description"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        {listing && listing.spaces.length > 1 && (
          <select
            aria-label="Space"
            value={space}
            onChange={(event) => setSpace(event.target.value)}
          >
            <option value="">All spaces</option>
            {listing.spaces.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        )}
      </div>

      {error && <div className="notice">{error}</div>}

      {listing && listing.files.length === 0 && (
        <p className="muted">
          {searching ? (
            "No files match."
          ) : (
            <>
              No files yet. Add some on the <Link to="/connect">Connect</Link> page, or ask your
              assistant to store one.
            </>
          )}
        </p>
      )}

      {listing && listing.files.length > 0 && (
        <>
          <p className="muted files-count" aria-live="polite">
            {listing.total} {listing.total === 1 ? "file" : "files"}
          </p>
          <ul className="files-list">
            {listing.files.map((file) => (
              <li key={`${file.space}/${file.key}`}>
                <div className="files-main">
                  <a href={hrefOf(file)} target="_blank" rel="noreferrer">
                    {file.filename}
                  </a>
                  {describes(file) && <div className="files-description">{file.description}</div>}
                  {file.engram && (
                    <div className="files-engram">
                      Belongs to{" "}
                      <Link to={`/s/${file.space}/engram/${file.engram.path}`}>
                        {file.engram.title}
                      </Link>
                    </div>
                  )}
                </div>
                <div className="files-facts muted">
                  <span>{file.space}</span>
                  <span>{sizeOf(file.size)}</span>
                  <span>{new Date(file.added).toLocaleDateString()}</span>
                  <span>{readingOf(file)}</span>
                </div>
              </li>
            ))}
          </ul>
          {listing.files.length < listing.total && (
            <button type="button" onClick={showMore} disabled={loadingMore}>
              {loadingMore ? "Loading…" : "Show more"}
            </button>
          )}
        </>
      )}
    </div>
  );
}
