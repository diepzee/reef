/** Everything with one tag: engrams, files and artifacts, from every space. */

import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { apiGet } from "../api";
import { ArtifactRows } from "../components/ArtifactRows";
import { FileMark } from "../components/FileMark";
import { TagLinks } from "../components/Tags";
import { useIndex } from "../IndexProvider";
import { relativeTime } from "../relativeTime";
import { engramUrl, resourceApiUrl } from "../resourceUrls";
import { hasTag, tagSearch } from "../tags";
import { useArtifacts } from "../useArtifacts";
import { displayNameOf, formatBadgeOf, markOf, type LibraryFile } from "./Files";

/** The most files on this page; the Files page has the rest. */
const FILES = 50;

export default function Tagged() {
  const tag = useSearchParams()[0].get("tag") ?? "";
  // Another tag starts afresh, so its page never shows the files of the last one.
  return <TaggedPage key={tag} tag={tag} />;
}

function TaggedPage({ tag }: { tag: string }) {
  // The raw index, since engrams under meta/ show their tags as well.
  const { rawIndex: index, error, refresh } = useIndex();
  const { artifacts: all, error: artifactsError } = useArtifacts();
  const [listing, setListing] = useState<{ total: number; files: LibraryFile[] } | null>(null);
  const [filesError, setFilesError] = useState(false);

  useEffect(() => {
    let stale = false;
    const params = new URLSearchParams({ q: tagSearch(tag), limit: String(FILES) });
    apiGet<{ total: number; files: LibraryFile[] }>(`/api/files?${params}`).then(
      (found) => !stale && setListing(found),
      () => !stale && setFilesError(true),
    );
    return () => {
      stale = true;
    };
  }, [tag]);

  // The index loads once for the whole app; an assistant may have tagged since.
  useEffect(() => void refresh(), [refresh]);

  const engrams = (index?.spaces ?? []).flatMap((space) =>
    space.engrams
      .filter((engram) => hasTag(engram.tags, tag))
      .map((engram) => ({ ...engram, space: space.alias })),
  );
  const artifacts = (all ?? []).filter((artifact) => hasTag(artifact.tags, tag));
  // A tag that nothing has is searched for as a word, which can still find files.
  const files = (listing?.files ?? []).filter((file) => hasTag(file.tags, tag));
  const more = files.length > 0 ? listing!.total - files.length : 0;

  const problem = error || artifactsError || (filesError && "Could not load the files.");
  const loading = !problem && (!index || !all || !listing);
  const search = new URLSearchParams({ q: tagSearch(tag) });

  return (
    <div className="files-page">
      <h1 className="tagged-title">#{tag}</h1>
      {problem && (
        <div role="alert" className="notice">
          {problem}
        </div>
      )}
      {loading && (
        <p role="status" className="muted">
          Loading…
        </p>
      )}
      {!loading && !problem && engrams.length + files.length + artifacts.length === 0 && (
        <p className="muted">Nothing you can see has this tag.</p>
      )}

      {engrams.length > 0 && (
        <section className="files-artifacts" aria-label="Engrams">
          <h2>
            Engrams <span className="list-total">{engrams.length}</span>
          </h2>
          <ul className="page-rows">
            {engrams.map((engram) => (
              <li key={`${engram.space}/${engram.path}`} className="page-row">
                <Link to={engramUrl(engram.space, engram.path)} className="page-row-link">
                  <span className="page-row-text">
                    <span className="page-row-title">{engram.title || engram.path}</span>
                    <span className="page-row-desc">{engram.description}</span>
                  </span>
                  <span className="page-row-when">
                    {engram.space} · {relativeTime(engram.updated)}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      {files.length > 0 && (
        <section className="files-artifacts" aria-label="Files">
          <h2>
            Files <span className="list-total">{files.length + more}</span>
            <Link to={`/files?${search}`} className="list-group-link">
              {more > 0 ? `Show all ${files.length + more} in Files` : "Show in Files"}
            </Link>
          </h2>
          <ul className="files-list">
            {files.map((file) => (
              <li key={`${file.space}/${file.key}`} className="files-row">
                <FileMark type={markOf(file)} label={formatBadgeOf(file)} picture={null} />
                <a
                  href={resourceApiUrl("files", file.space, file.key)}
                  target="_blank"
                  rel="noreferrer"
                  className="files-name"
                >
                  {displayNameOf(file).text}
                </a>
                <TagLinks tags={file.tags?.filter((each) => !hasTag([tag], each))} most={2} />
                <div className="files-row-meta">
                  <span>{file.space}</span>
                  <span>{relativeTime(file.added)}</span>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {artifacts.length > 0 && (
        <section className="files-artifacts" aria-label="Artifacts">
          <h2>
            Artifacts <span className="list-total">{artifacts.length}</span>
            <Link to={`/artifacts?${search}`} className="list-group-link">
              Show in Artifacts
            </Link>
          </h2>
          <ArtifactRows artifacts={artifacts} showSpace />
        </section>
      )}
    </div>
  );
}
