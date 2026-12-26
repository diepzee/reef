/** The landing page: a search over everything, what was used lately, and the newest things. */

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { apiGet } from "../api";
import { ItemList } from "../components/ItemList";
import { SharedWithYou } from "../components/SharedWithYou";
import { UsedLately } from "../components/UsedLately";
import { useIndex } from "../IndexProvider";

export default function Home() {
  const { error } = useIndex();
  const [setup, setSetup] = useState(false);
  useEffect(() => {
    let active = true;
    apiGet<{ feedback?: string }>("/api/connect").then(
      result => { if (active) setSetup(Boolean(result?.feedback)); },
      () => {}, // The permanent Connect link still works when tracking is off.
    );
    return () => { active = false; };
  }, []);

  return (
    <div>
      <div className="space-head">
        <h1>Home</h1>
        <div className="space-do">
          <Link to="/graph" className="home-graph">
            Graph
          </Link>
        </div>
      </div>

      {setup && <Link className="card setup-invite" to="/connect">
        <strong>Get your first answer from Reef →</strong>
        <span className="muted">Save a fact, connect an assistant and check what it remembers.</span>
      </Link>}

      {/* Without the index the sidebar has no spaces, and this says why. */}
      {error && <div className="notice">{error}</div>}

      <ItemList
        what="everything"
        above={({ query, kind }) => (
          <>
            {!query && !kind && <UsedLately />}
            {(!kind || kind === "artifact") && <SharedWithYou query={query} />}
          </>
        )}
        empty={
          <p>
            Nothing here yet. <Link to="/connect">Connect an assistant</Link> or add your first files.
          </p>
        }
      />
    </div>
  );
}
