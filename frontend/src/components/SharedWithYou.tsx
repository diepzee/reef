/** On Home: artifacts that others shared with the person, from outside their spaces. */

import { Link } from "react-router-dom";

import { kindName } from "../artifactSvg";
import { matchesWords } from "../matchesWords";
import { relativeTime } from "../relativeTime";
import { useSharedArtifacts } from "../useSharedArtifacts";
import { SHARE_LEVEL_LABELS } from "./ArtifactShares";
import { KindIcon } from "./KindIcon";

export function SharedWithYou({ query }: { query: string }) {
  const { shared, error } = useSharedArtifacts();
  if (error) return <div className="notice">{error}</div>;
  const found = (shared ?? []).filter((item) => matchesWords(item, query));
  if (found.length === 0) return null;
  return (
    <section className="shared-with-you" aria-labelledby="shared-with-you">
      <h2 id="shared-with-you">Shared with you</h2>
      <ul className="items-list">
        {found.map((item) => (
          <li key={item.share_id} className="item">
            <KindIcon of="artifact" />
            <div className="item-text">
              <div className="item-line">
                <Link to={`/shared/${encodeURIComponent(item.share_id)}`} className="item-name">
                  {item.title}
                </Link>
              </div>
              <div className="item-about">
                {kindName(item.kind)} · {item.description}
              </div>
            </div>
            <div className="item-meta">
              <span>{SHARE_LEVEL_LABELS[item.level]}</span>
              <span>{relativeTime(item.created_at)}</span>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
