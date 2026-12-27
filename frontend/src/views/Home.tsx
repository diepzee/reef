/** The landing page: a search over everything, and what a person needs to go on. */

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { apiGet } from "../api";
import { HomeStart } from "../components/HomeStart";
import { ItemList } from "../components/ItemList";
import { SharedWithYou } from "../components/SharedWithYou";
import { startOfYesterday, type HomeData } from "../home";
import { useIndex } from "../IndexProvider";

const LIST_NAMES = { "": "Everything", all: "Everything", new: "New this week", unused: "Not opened for a month" };

export default function Home() {
  const { error } = useIndex();
  const [setup, setSetup] = useState(false);
  const [data, setData] = useState<HomeData | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    apiGet<{ feedback?: string }>("/api/connect").then(
      result => { if (active) setSetup(Boolean(result?.feedback)); },
      () => {}, // The permanent Connect link still works when tracking is off.
    );
    apiGet<HomeData>(`/api/home?since=${startOfYesterday().toISOString()}`).then(
      result => { if (active) setData(result); },
      () => { if (active) setFailed(true); },
    );
    return () => { active = false; };
  }, []);

  const empty = (
    <p>
      Nothing here yet. <Link to="/connect">Connect an assistant</Link> or add your first files.
    </p>
  );

  return (
    <div>
      <h1 className="sr-only">Home</h1>

      {setup && <Link className="card setup-invite" to="/connect">
        <strong>Get your first answer from Reef →</strong>
        <span className="muted">Save a fact, connect an assistant and check what it remembers.</span>
      </Link>}

      {/* Without the index the sidebar has no spaces, and this says why. */}
      {error && <div className="notice">{error}</div>}

      <ItemList
        what="everything"
        start={
          data ? <HomeStart data={data} shared={<SharedWithYou query="" />} empty={empty} />
          : failed ? (
            <>
              <div role="alert" className="notice">
                Home could not be loaded. You can still search, or <Link to="/?list=all">see everything</Link>.
              </div>
              <SharedWithYou query="" />
            </>
          ) : <p role="status" className="muted">Loading…</p>
        }
        above={({ query, kind, list }) => (
          <>
            {(list || !query) && (
              <div className="home home-list">
                <h2>{LIST_NAMES[list]}</h2>
                <Link to="/">Back to Home</Link>
              </div>
            )}
            {(!kind || kind === "artifact") && (!list || list === "all") && <SharedWithYou query={query} />}
          </>
        )}
        empty={empty}
      />
    </div>
  );
}
