/** Public workflow hints, never identity, permissions or user content.
 * Keep this vocabulary aligned with the backend acquisition parser. No pending
 * intent is stored: old browser storage cannot redirect a later account visit.
 */
export const ENTRY_TOKENS = [
  "home", "guide-claude", "guide-chatgpt", "guide-shared-context", "guide-pdf",
  "example-trip", "compare-native-memory", "compare-alternative", "directory-claude",
  "directory-chatgpt", "directory-mcp", "invitation",
] as const;
export type Entry = typeof ENTRY_TOKENS[number];

export function readEntry(search: string): Entry | "unknown" | null {
  const values = new URLSearchParams(search).getAll("entry");
  if (!values.length) return null;
  return values.length === 1 && ENTRY_TOKENS.includes(values[0] as Entry) ? values[0] as Entry : "unknown";
}

export function entryPath(entry: ReturnType<typeof readEntry>, path = entry === "guide-pdf" ? "/add" : entry === "example-trip" ? "/example-trip" : "/connect"): string {
  return path + (entry && entry !== "unknown" ? `?entry=${entry}` : "");
}

export function entryAssistant(entry: ReturnType<typeof readEntry>) {
  if (entry === "guide-chatgpt" || entry === "directory-chatgpt") return "ChatGPT";
  if (entry === "guide-claude" || entry === "directory-claude") return "Claude";
  if (entry === "directory-mcp") return "Other MCP client";
  return undefined;
}

export function entryMessage(entry: ReturnType<typeof readEntry>): string {
  if (entry === "unknown") return "This starting point is no longer available. Save a fact or choose a file to begin.";
  if (entry === "guide-pdf") return "Ask about a file you add to Reef. Check the answer against the original.";
  if (entry === "example-trip") return "Use a trip source you can check. Connecting one assistant is optional.";
  if (entry === "guide-shared-context" || entry === "invitation") return "Start with one private fact. You can choose what to share later.";
  const assistant = entryAssistant(entry);
  return assistant ? `Start with ${assistant}. Save a fact, then check it in a fresh conversation.` : "Save something you know, then ask for it in a fresh conversation.";
}

/** Activation URLs carry only the token; fragments and arbitrary metadata stay out of auth URLs. */
export function activationReturnPath(location: Pick<Location, "pathname" | "search">): string {
  if (/^\/app\/?$|^\/app\/(connect|add|example-trip)\/?$/.test(location.pathname)) {
    const entry = readEntry(location.search);
    // A fixed invalid marker preserves "unknown" attribution without forwarding
    // the visitor's arbitrary value. It is not a supported workflow token.
    return entry === "unknown" ? `${location.pathname}?entry=unknown` : entryPath(entry, location.pathname);
  }
  return location.pathname + location.search;
}
