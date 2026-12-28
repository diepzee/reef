/** What `/api/home` answers, and the words Home makes of it. */

import { displayNameOf } from "./libraryFile";
import { readTime } from "./relativeTime";

/** One engram, file or artifact, with what its link needs. */
export type Thing = { space: string } & (
  | { kind: "engram"; path: string; title: string }
  | { kind: "file"; key: string; filename: string; mime: string }
  | { kind: "artifact"; id: string; title: string; artifact_kind: string }
);

/** One conversation: what was changed in it and then what was only read. */
export interface Thread {
  client: string | null;
  at: string;
  items: (Thing & { change: string | null })[];
}

export interface HomeData {
  news: {
    changes: { author: string | null; space: string; things: Thing[]; more: number }[];
    more: number;
    dreams: { count: number; changes: Record<string, number> } | null;
    /** Of the past week, because there was none since yesterday. */
    week: boolean;
  };
  often: (Thing & { uses: number })[];
  threads: Thread[];
  counts: { total: number; new: number; unused: number };
}

const CLIENTS: Record<string, string> = {
  claude: "Claude", chatgpt: "ChatGPT", codex: "Codex", cursor: "Cursor", gemini: "Gemini", copilot: "Copilot",
};
const NUMBERS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"];
const DREAMT: Record<string, [verb: string, thing: string]> = {
  create: ["wrote", "engram"], rewrite: ["rewrote", "engram"], link: ["added", "link"], unlink: ["retired", "link"],
};

const inWords = (count: number) => NUMBERS[count] ?? String(count);

/** Say how many there are, in words up to twelve: "one thing", "20 things". */
export const counted = (count: number, thing: string) => `${inWords(count)} ${thing}${count === 1 ? "" : "s"}`;

/** Join words as in a sentence: "a, b and c". */
export const listed = (words: string[]) =>
  words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`;

export const nameOf = (thing: Thing) =>
  thing.kind === "file" ? displayNameOf({ filename: thing.filename, key: thing.key, mime: thing.mime }).text
  : thing.title || (thing.kind === "engram" ? thing.path : "Untitled");

/** Unique among the things of one person. */
export const keyOf = (thing: Thing) =>
  thing.kind === "engram" ? `${thing.space}/${thing.path}` : thing.kind === "file" ? thing.key : thing.id;

export const assistantOf = (thread: Thread) => CLIENTS[thread.client ?? ""] ?? "Your assistant";

/** When yesterday began, where the reader is. */
export function startOfYesterday(now = new Date()): Date {
  return new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
}

/** Say when something was: "Today, 14:10", "Monday, 20:05" or "14 December, 09:00". */
export function whenOf(at: string, now = new Date()): string {
  const then = readTime(at);
  const time = then.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const midnight = (date: Date) => Date.UTC(date.getFullYear(), date.getMonth(), date.getDate());
  const days = (midnight(now) - midnight(then)) / 86_400_000;
  const day =
    days <= 0 ? "Today"
    : days === 1 ? "Yesterday"
    : days < 7 ? then.toLocaleDateString("en-GB", { weekday: "long" })
    : then.toLocaleDateString("en-GB", { day: "numeric", month: "long" });
  return `${day}, ${time}`;
}

/** Say where a conversation was and what it did: "In trip: changed one thing, read three." */
export function captionOf({ items }: Thread): string {
  const spaces = [...new Set(items.map((item) => item.space))];
  const where = spaces.length > 3 ? [...spaces.slice(0, 2), `${inWords(spaces.length - 2)} more spaces`] : spaces;
  const changed = items.filter((item) => item.change).length;
  const read = items.length - changed;
  const did = [
    changed && `changed ${counted(changed, "thing")}`,
    read && `read ${changed ? inWords(read) : counted(read, "thing")}`,
  ].filter(Boolean);
  return `In ${listed(where)}: ${did.join(", ")}.`;
}

/** Say what dreams did: "rewrote one engram and added two links". */
export function dreamtOf(changes: Record<string, number>): string {
  return listed(
    Object.entries(DREAMT).flatMap(([kind, [verb, thing]]) =>
      changes[kind] ? [`${verb} ${counted(changes[kind], thing)}`] : [],
    ),
  );
}
