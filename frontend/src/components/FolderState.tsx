/** Per-person browsing preferences and a single preview across expanded branches. */
import { createContext, useContext, useState, type Dispatch, type ReactNode, type SetStateAction } from "react";
import { MeContext } from "../useMe";

export const Expansion = createContext({ opened: new Set<string>(), toggle: (_id: string) => {}, collapse: () => {} });
export const FolderPreview = createContext<[string | null, Dispatch<SetStateAction<string | null>>] | null>(null);

function readOpened(key: string | null): Set<string> {
  try {
    const saved: unknown = key ? JSON.parse(localStorage.getItem(key) ?? "[]") : [];
    return new Set(Array.isArray(saved) ? saved.filter((id): id is string => typeof id === "string") : []);
  } catch { return new Set(); }
}

function BrowserState({ storageKey, children }: { storageKey: string | null; children: ReactNode }) {
  const [opened, setOpened] = useState(() => readOpened(storageKey));
  const preview = useState<string | null>(null);
  function save(next: Set<string>) {
    setOpened(next);
    try { if (storageKey) localStorage.setItem(storageKey, JSON.stringify([...next])); } catch { /* Browsing works without storage. */ }
  }
  return <Expansion.Provider value={{ opened, toggle: (id) => {
    const next = new Set(opened);
    if (next.has(id)) next.delete(id); else next.add(id);
    save(next);
  }, collapse: () => save(new Set()) }}>
    <FolderPreview.Provider value={preview}>{children}</FolderPreview.Provider>
  </Expansion.Provider>;
}

export function FolderExpansion({ space, children }: { space: string; children: ReactNode }) {
  const account = useContext(MeContext)?.me?.person_id;
  const key = account ? `reef:folder-expansion:${account}:${space}` : null;
  // Remount on account/space changes: never show or save another person's choices.
  return <BrowserState key={key ?? space} storageKey={key}>{children}</BrowserState>;
}
