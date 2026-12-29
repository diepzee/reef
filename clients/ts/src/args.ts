import { Help, UsageError, namedCall, toolList } from "./tools.js";
import { packageVersion } from "./version.js";
export { UsageError };

export type Command =
  | { kind: "login" }
  | { kind: "logout" }
  | { kind: "tools" }
  | { kind: "token"; refreshWithin: number }
  | { kind: "reset-test-account"; timeout: number }
  | { kind: "upload"; file: string; fields: Record<string, unknown> }
  | { kind: "call"; tool: string; args: string; named?: boolean };

export interface Parsed {
  url: string;
  compact: boolean;
  command: Command;
}

export const DEFAULT_MCP_URL = "https://reefwith.me/mcp";

function seconds(args: string[], flag: string, fallback: number): number {
  if (!args.length) return fallback;
  const raw =
    args.length === 2 && args[0] === flag
      ? args[1]
      : args.length === 1 && args[0].startsWith(flag + "=")
        ? args[0].slice(flag.length + 1)
        : "";
  if (!raw.trim() || !Number.isFinite(Number(raw)) || Number(raw) < 0)
    throw new UsageError(flag + " needs a nonnegative number of seconds");
  return Number(raw);
}

export function parseArgs(argv: string[], env: Record<string, string | undefined>): Parsed {
  let url = env.REEF_MCP_URL ?? DEFAULT_MCP_URL;
  let compact = false;
  const rest: string[] = [];
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--") {
      rest.push(...argv.slice(i));
      break;
    } else if (a === "--url") {
      if (++i === argv.length) throw new UsageError("--url needs a value");
      url = argv[i];
    } else if (a.startsWith("--url=")) {
      url = a.slice("--url=".length);
    } else if (a === "--compact") {
      compact = true;
    } else if (!rest.length && a === "--version") {
      throw new Help("reef " + packageVersion());
    } else {
      rest.push(a);
    }
  }
  const [name, ...tail] = rest;
  if (
    name === "--help" ||
    name === "-h" ||
    name === "help" ||
    (["login", "logout", "token", "tools", "call", "reset-test-account"].includes(name) &&
      tail.some((arg) => arg === "--help" || arg === "-h"))
  )
    throw new Help(USAGE);
  let command: Command;
  switch (name) {
    case undefined:
      throw new UsageError(USAGE);
    case "login":
    case "logout":
    case "tools":
      if (tail.length) throw new UsageError(name + " takes no arguments");
      command = { kind: name };
      break;
    case "token":
      command = { kind: name, refreshWithin: seconds(tail, "--refresh-within", 60) };
      break;
    case "reset-test-account":
      command = { kind: name, timeout: seconds(tail, "--timeout", 300) };
      break;
    case "call":
      if (!tail.length || tail.length > 2) throw new UsageError("usage: reef call <tool> [json]");
      command = { kind: name, tool: tail[0], args: tail[1] ?? "{}" };
      break;
    default: {
      const named = namedCall(name, tail);
      command = named.kind === "call" ? { ...named, named: true } : named;
    }
  }
  return { url, compact, command };
}

export const USAGE = `reef — read and write shared Reef memory over MCP

usage: reef [--url URL] [--compact] <command> [--help]
       reef --version

commands:
  login                 sign in through MCP OAuth and cache the tokens
  logout                remove cached OAuth tokens for this endpoint
  token [--refresh-within SECONDS]  print a cached access token (default margin 60)
  reset-test-account [--timeout SECONDS]  wipe and reload a test fixture (default 300)
  tools                 list the MCP server's current tool schemas
  call <tool> [json]    call an exact MCP tool with inline JSON, @file, or -
${toolList}

env: REEF_MCP_URL, REEF_ACCESS_TOKEN, REEF_CONFIG_DIR`;
