/** On Home: what the person used lately, of all three kinds, in one row. */

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { apiGet } from "../api";
import { kindName } from "../artifactSvg";
import { artifactUrl, resourceApiUrl } from "../resourceUrls";
import { displayNameOf, formatBadgeOf, markOf } from "../views/Files";
import { FileMark } from "./FileMark";
import { ResourceLink } from "./ResourceLink";

type Used = { space: string } & (
  | { kind: "engram"; path: string; title: string }
  | { kind: "file"; key: string; filename: string; mime: string }
  | { kind: "artifact"; id: string; title: string; artifact_kind: string }
);

/** The sidebar's icons of an engram and an artifact. */
const ICONS = { engram: "M4 6h16M4 12h16M4 18h10", artifact: "M4 4v16h16M9 16v-5M14 16V7M19 16v-3" };

function Mark({ of }: { of: keyof typeof ICONS }) {
  return (
    <span className="files-mark" aria-hidden="true">
      <svg className="side-index-icon" width="16" height="16" viewBox="0 0 24 24">
        <path d={ICONS[of]} />
      </svg>
    </span>
  );
}

function Tile({ item }: { item: Used }) {
  const text = (title: string, kind: string) => (
    <span className="used-text">
      <span className="used-title" title={title}>{title}</span>
      <span className="used-where">{kind} · {item.space}</span>
    </span>
  );
  switch (item.kind) {
    case "engram":
      return (
        <ResourceLink space={item.space} path={item.path} className="used-item">
          <Mark of="engram" />
          {text(item.title || item.path, "Engram")}
        </ResourceLink>
      );
    case "artifact":
      return (
        <Link to={artifactUrl(item.space, item.id)} className="used-item">
          <Mark of="artifact" />
          {text(item.title, kindName(item.artifact_kind))}
        </Link>
      );
    case "file": {
      // On the Files page `kind` is the type of a file, so it stays behind.
      const file = { filename: item.filename, key: item.key, mime: item.mime };
      const format = formatBadgeOf(file);
      return (
        <a href={resourceApiUrl("files", item.space, item.key)} target="_blank" rel="noreferrer" className="used-item">
          <FileMark type={markOf(file)} label={format} picture={null} />
          {text(displayNameOf(file).text, format)}
        </a>
      );
    }
  }
}

export function UsedLately() {
  const [items, setItems] = useState<Used[]>([]);
  useEffect(() => {
    let stale = false;
    apiGet<{ items?: Used[] }>("/api/used-lately").then(
      (found) => !stale && setItems(found?.items ?? []),
      () => {}, // Home does without this row.
    );
    return () => {
      stale = true;
    };
  }, []);

  if (items.length === 0) return null;
  return (
    <section className="used" aria-labelledby="used-lately">
      <h2 id="used-lately" title="By you and your assistant. Only you see this.">Used lately</h2>
      <ul>
        {items.map((item) => (
          <li key={item.kind === "engram" ? `${item.space}/${item.path}` : item.kind === "file" ? item.key : item.id}>
            <Tile item={item} />
          </li>
        ))}
      </ul>
    </section>
  );
}
