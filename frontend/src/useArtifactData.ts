/**
 * Saved data of the artifact on the page: consent, the storage queue and the
 * reader's controls. Shared by `ArtifactView` and `SharedArtifactView`.
 *
 * A version and the reader's answer about it arrive in one response and stay
 * together, so a later version never runs under an earlier answer. Whatever
 * may have changed either of them loads the artifact again.
 */

import { useEffect, useMemo, useRef, useState } from "react";

import { ApiError, apiSend } from "./api";
import {
  AppStorageQueue,
  createApiStorageBridge,
  createRejectedStorageBridge,
} from "./artifactStorage";
import type { ArtifactDataState } from "./types";

interface LoadedArtifact {
  version: number;
  data?: ArtifactDataState | null;
}

export function useArtifactData(
  address: string,
  artifact: LoadedArtifact | null,
  load: () => Promise<void>,
) {
  // Holds the loaded copy itself, so that loading again clears it.
  const [conflictCopy, setConflictCopy] = useState<LoadedArtifact | null>(null);
  const [unsavedVersion, setUnsavedVersion] = useState<number | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [erasing, setErasing] = useState(false);

  const consent = artifact?.data?.consent ?? null;
  const keepsData = consent !== null && consent !== "off";
  const allowed = consent === "own" || consent === "allowed";
  const withoutSaving = consent === "ask" && unsavedVersion === artifact?.version;

  const bridge = useMemo(() => {
    if (!keepsData) return createRejectedStorageBridge("This artifact does not keep data.");
    if (!allowed || !artifact) {
      return createRejectedStorageBridge(
        "Nothing is saved. You chose to show this artifact without saving.",
      );
    }
    return createApiStorageBridge({
      dataUrl: `${address}/data`,
      version: artifact.version,
      onVersionConflict: () => setConflictCopy(artifact),
    });
  }, [keepsData, allowed, address, artifact]);

  const queueRef = useRef<AppStorageQueue | null>(null);
  if (!queueRef.current) queueRef.current = new AppStorageQueue(bridge);
  const queue = queueRef.current;
  queue.setBridge(bridge);

  useEffect(() => {
    const flush = () => queue.flushForLeave();
    window.addEventListener("pagehide", flush);
    // Saves still waiting when the reader opens another page in the app keep
    // running; hold on to the listener until they are done.
    return () => {
      void queue
        .drainWritesForNextShow()
        .then(() => window.removeEventListener("pagehide", flush));
    };
  }, [queue]);

  async function allow() {
    if (!artifact) return;
    setNotice(null);
    try {
      await apiSend("PUT", `${address}/data/consent`, { version: artifact.version });
    } catch (failure) {
      if (!(failure instanceof ApiError && failure.status === 409)) throw failure;
      setNotice("A newer version was saved. Review this version before allowing it.");
    }
    setUnsavedVersion(null);
    await load();
  }

  async function stopAllowing() {
    await apiSend("DELETE", `${address}/data/consent`);
    setUnsavedVersion(null);
    setNotice(null);
    await load();
  }

  function showWithoutSaving() {
    setNotice(null);
    setUnsavedVersion(artifact?.version ?? null);
  }

  /** Stop the artifact, wait for a running save, erase, and show it again. */
  async function erase(shared: boolean) {
    setErasing(true);
    try {
      await queue.prepareErase(shared);
      await apiSend("DELETE", `${address}/data?shared=${shared ? "true" : "false"}`);
      // The controls of a version that keeps no data go once nothing is left.
      if (consent === "off") await load();
    } finally {
      queue.resumeAfterErase();
      setErasing(false);
    }
  }

  return {
    keepsData,
    needsConsent: consent === "ask" && !withoutSaving,
    withoutSaving,
    versionConflict: artifact !== null && conflictCopy === artifact,
    notice,
    erasing,
    queue: keepsData ? queue : undefined,
    allow,
    stopAllowing,
    showWithoutSaving,
    erase,
  };
}
