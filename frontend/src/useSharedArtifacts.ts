/** Every artifact shared with the signed-in person, from `GET /api/shared`. */

import { useEffect, useState } from "react";

import { ApiError, apiGet } from "./api";
import type { SharedArtifactMeta } from "./types";

export function useSharedArtifacts(): {
  shared: SharedArtifactMeta[] | null;
  error: string | null;
} {
  const [shared, setShared] = useState<SharedArtifactMeta[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    apiGet<{ shared: SharedArtifactMeta[] }>("/api/shared")
      .then((found) => {
        if (!cancelled && Array.isArray(found?.shared)) {
          setShared(found.shared);
        } else if (!cancelled) {
          setShared([]);
        }
      })
      .catch((failure: unknown) => {
        if (cancelled || (failure instanceof ApiError && failure.status === 401)) return;
        setError("could not load shared artifacts");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return { shared, error };
}
