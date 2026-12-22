/** Translate named commands to MCP arguments without opening a connection. */
import { readFileSync } from "node:fs";
import { basename } from "node:path";
import { parseArgs } from "node:util";
import { lookup } from "mime-types";

export class UsageError extends Error {}
export class Help extends UsageError {}

// Positional suffixes follow argparse. Required options end in !.
const tools = new Map<string, [string, string, string]>([
  [
    "load-index",
    ["", "space folder cursor question limit", "Load the index or repeat --question up to five times"],
  ],
  ["recall", ["question+", "space limit", "Search for one to five questions"]],
  ["brief", ["topic", "space entries", "Prepare a briefing on a topic"]],
  ["open", ["refs+", "as-of", "Read engrams or files, optionally from #page=N"]],
  ["catch-up", ["", "since dream-offset", "List recent changes"]],
  ["remember", ["fact", "space", "Save a fact in the inbox"]],
  ["log", ["space engram", "heading! entry entry-file", "Append a log entry"]],
  ["write", ["space engrams", "message! confirm", "Write a JSON array of engrams atomically"]],
  ["store-file", ["space file", "description! mime engram folder", "Upload a file with its description"]],
  [
    "correct",
    [
      "space engram",
      "old-text old-text-file new-text new-text-file message! expected-version",
      "Replace an exact passage",
    ],
  ],
  ["undo", ["space? engram?", "version dream action confirm", "Restore an engram or undo a dream"]],
  ["forget", ["space", "engram file confirm", "Delete an engram or file after confirmation"]],
  [
    "share",
    ["engram to_space", "section section-file to-path confirm", "Move a personal engram into a shared space"],
  ],
  ["instruct", ["", "body body-file confirm", "Replace the persona after confirmation"]],
  ["search", ["query", "", "Search through the connector"]],
  ["fetch", ["id", "", "Fetch a connector result"]],
]);

export const toolList = [...tools]
  .map(([name, [, , description]]) => "  " + name.padEnd(21) + description)
  .join("\n");

function read(source: string): string {
  return readFileSync(source === "-" ? 0 : source, "utf8");
}

export function jsonSource(source: string): unknown {
  const text = source === "-" ? read("-") : source.startsWith("@") ? read(source.slice(1)) : source;
  try {
    return JSON.parse(text);
  } catch {
    throw new UsageError("invalid JSON input");
  }
}

export function namedCall(name: string, args: string[]) {
  const spec = tools.get(name);
  if (!spec) throw new UsageError("unknown command: " + name);
  const [positional, flags, description] = spec;
  const fields = positional.split(" ").filter(Boolean);
  const options = flags.split(" ").filter(Boolean);
  const reasoned = name !== "search" && name !== "fetch";
  if (reasoned) options.push("reason");
  const usage = [
    "reef",
    name,
    ...fields,
    ...options.map((flag) =>
      flag.endsWith("!") ? "--" + flag.slice(0, -1) + " VALUE" : "[--" + flag + " VALUE]",
    ),
  ].join(" ");
  const flagsOnly = args.slice(0, args.includes("--") ? args.indexOf("--") : args.length);
  if (flagsOnly.includes("--help") || flagsOnly.includes("-h")) {
    throw new Help(
      description +
        "\n" +
        usage +
        "\nUse - for stdin, @file for JSON, or --FIELD-file instead of --FIELD for text." +
        (options.includes("confirm") ? "\nOnly repeat with --confirm TOKEN after the person agrees." : ""),
    );
  }
  const specs = Object.fromEntries(
    options.map((flag) => {
      const key = flag.replace(/!$/, "");
      return [key, { type: "string" as const, multiple: key === "question" }];
    }),
  );
  let parsed;
  try {
    parsed = parseArgs({ args, options: specs, allowPositionals: true, strict: true });
  } catch (error) {
    throw new UsageError((error as Error).message);
  }
  const { positionals, values } = parsed;
  const out: Record<string, unknown> = reasoned ? { reason: "" } : {};
  if (name === "recall") out.limit = 5;
  if (name === "brief") out.entries = 10;
  if (name === "remember") out.space = "personal";
  if (
    positionals.length < fields.filter((f) => !f.endsWith("?")).length ||
    (positionals.length > fields.length && !positional.endsWith("+"))
  )
    throw new UsageError(usage);
  fields.forEach((field, i) => {
    if (i < positionals.length)
      out[field.replace(/[?+]$/, "")] = field.endsWith("+") ? positionals.slice(i) : positionals[i];
  });
  for (const flag of options) {
    const key = flag.replace(/!$/, "");
    const value = values[key];
    if (value === undefined) {
      if (flag.endsWith("!")) throw new UsageError("--" + key + " is required");
      continue;
    }
    const dest = key.replaceAll("-", "_");
    if (["version", "limit", "entries", "expected-version", "dream-offset"].includes(key)) {
      if (!/^[+-]?\d+$/.test(String(value)) || !Number.isSafeInteger(Number(value)))
        throw new UsageError("--" + key + " needs an integer");
      out[dest] = Number(value);
    } else out[dest] = value;
  }
  function text(field: string, required = true) {
    const file = field + "_file";
    const count = Number(field in out) + Number(file in out);
    if (!count && !required) return;
    const flag = "--" + field.replaceAll("_", "-");
    if (count !== 1) throw new UsageError("use one of " + flag + " or " + flag + "-file");
    if (file in out) out[field] = read(String(out[file]));
    else if (out[field] === "-") out[field] = read("-");
    delete out[file];
  }
  switch (name) {
    case "load-index":
    case "recall": {
      const questions = out.question as string[] | undefined;
      if (questions && questions.length > 5) throw new UsageError("Ask at most five questions.");
      if (!questions && "limit" in out) throw new UsageError("--limit needs --question");
      if ("folder" in out && (!("space" in out) || questions))
        throw new UsageError("--folder needs --space and cannot be searched");
      if ("cursor" in out && ("space" in out || questions))
        throw new UsageError("--cursor cannot be used with --space or --question");
      if (questions) {
        delete out.question;
        if (questions.length === 1) out.question = questions[0];
        else out.questions = questions;
      }
      break;
    }
    case "remember":
      text("fact");
      break;
    case "log":
      text("entry");
      break;
    case "share":
      text("section", false);
      break;
    case "instruct":
      text("body");
      break;
    case "correct":
      text("old_text");
      text("new_text");
      break;
    case "write":
      out.engrams = jsonSource(String(out.engrams));
      if (!Array.isArray(out.engrams)) throw new UsageError("write input must be a JSON array");
      break;
    case "store-file": {
      const path = String(out.file);
      delete out.file;
      out.filename = basename(path);
      out.mime = out.mime || lookup(path) || "application/octet-stream";
      out.data_base64 = readFileSync(path).toString("base64");
      break;
    }
    case "forget":
      if ("file" in out === "engram" in out) throw new UsageError("use either --file or --engram");
      break;
    case "undo":
      if (positionals.length !== ("dream" in out ? 0 : 2))
        throw new UsageError("undo needs a space and an engram, or --dream");
  }
  return { kind: "call" as const, tool: name.replaceAll("-", "_"), args: JSON.stringify(out) };
}
