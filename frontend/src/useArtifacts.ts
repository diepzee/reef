/** Every artifact the person may read, from `/api/artifacts`, newest first. */

import { useEffect, useState } from "react";

import { ApiError, apiGet } from "./api";
import type { ArtifactMeta } from "./types";

export function useArtifacts(): { artifacts: ArtifactMeta[] | null; error: string | null } {
  const [artifacts, setArtifacts] = useState<ArtifactMeta[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    apiGet<{ artifacts: ArtifactMeta[] }>("/api/artifacts")
      .then((found) => {
        if (!cancelled) setArtifacts(found.artifacts);
      })
      .catch((failure: unknown) => {
        // A 401 is already on its way to the login page.
        if (cancelled || (failure instanceof ApiError && failure.status === 401)) return;
        setError("could not load the artifacts");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return { artifacts, error };
}
