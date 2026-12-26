import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { parseArgs, UsageError } from "../src/args.js";
import { CliOAuthProvider, StateFile } from "../src/auth.js";
import { resetTestAccount } from "../src/reset.js";

function call(...argv: string[]) {
  const { command } = parseArgs(argv, {});
  assert.equal(command.kind, "call");
  return [command.tool, JSON.parse(command.args)];
}

test("artifact grants stage and shared edits omit the space", (t) => {
  const ref = "share:00000000-0000-0000-0000-000000000003";
  assert.deepEqual(call("share-artifact", "team", "artifact", "--email", "reader@example.test", "--level", "edit", "--confirm", "yes"),
    ["share_artifact", { reason: "", space: "team", artifact: "artifact", email: "reader@example.test", level: "edit", confirm: "yes" }]);
  assert.deepEqual(call("correct", "--artifact", ref, "--old-text", "one", "--new-text", "two", "--message", "change"),
    ["correct", { reason: "", artifact: ref, old_text: "one", new_text: "two", message: "change" }]);
  assert.throws(() => call("correct", "team", "--artifact", ref, "--old-text", "one", "--new-text", "two", "--message", "change"), /without a space/);
  const dir = mkdtempSync(join(tmpdir(), "reef-share-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const file = join(dir, "chart.html");
  writeFileSync(file, "<p>New</p>");
  const [tool, args] = call("keep-artifact", file, "--artifact", ref, "--kind", "html", "--title", "Chart", "--description", "New", "--expected-version", "2");
  assert.equal(tool, "keep_artifact");
  assert.equal(args.space, undefined);
  assert.equal(args.source, "<p>New</p>");
});

test("react artifacts keep exact source and explain the file contract", (t) => {
  const dir = mkdtempSync(join(tmpdir(), "reef-react-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const file = join(dir, "chart.tsx");
  const source = 'export default () => <b>café 🐟</b>;  \r\n';
  writeFileSync(file, source);
  const [tool, args] = call("keep-artifact", "personal", file, "--kind", "react", "--title", "Chart", "--description", "A fish");
  assert.equal(tool, "keep_artifact");
  assert.equal(args.kind, "react");
  assert.equal(args.source, source);
  assert.throws(() => parseArgs(["keep-artifact", "--help"], {}), /react.*default export/s);
});

test("search, continuation and staged writes", () => {
  assert.deepEqual(call("load-index", "--question", "a", "--question", "b"), [
    "load_index",
    { reason: "", questions: ["a", "b"] },
  ]);
  assert.deepEqual(call("load-index", "--cursor", "next"), ["load_index", { reason: "", cursor: "next" }]);
  assert.deepEqual(call("recall", "a", "b", "--limit", "3"), [
    "recall",
    { reason: "", questions: ["a", "b"], limit: 3 },
  ]);
  assert.deepEqual(call("forget", "home", "--file", "doc", "--confirm", "yes"), [
    "forget",
    { reason: "", space: "home", file: "doc", confirm: "yes" },
  ]);
});

test("tags repeat, and go with a file or an artifact", (t) => {
  assert.deepEqual(call("tag", "home/a.md", "home/file/k", "--add", "car", "--add", "insurance", "--remove", "old"), [
    "tag",
    { reason: "", refs: ["home/a.md", "home/file/k"], add: ["car", "insurance"], remove: ["old"] },
  ]);
  const dir = mkdtempSync(join(tmpdir(), "reef-tag-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const file = join(dir, "a.txt");
  writeFileSync(file, "x");
  const words = ["--description", "d", "--tag", "car", "--tag", "home"];
  for (const argv of [
    ["store-file", "home", file, ...words],
    ["keep-artifact", "home", file, "--title", "t", "--kind", "markdown", ...words],
  ]) {
    const [, args] = call(...argv);
    assert.deepEqual(args.tags, ["car", "home"]);
    assert.equal(args.tag, undefined);
  }
});

test("reject malformed calls before login", () => {
  for (const argv of [
    ["tag", "home/a.md"],
    ["tag", "--add", "car"],
    ["recall"],
    ["recall", "1", "2", "3", "4", "5", "6"],
    ["load-index", "--cursor", "next", "--question", "a"],
    ["load-index", "--folder", "folder"],
    ["load-index", "--limit", "5"],
    ["forget", "personal", "--file", "f", "--engram", "e"],
    ["undo", "personal"],
    ["undo", "--artifact", "a"],
    ["undo", "personal", "e", "--artifact", "a"],
    ["undo", "--dream", "d", "--artifact", "a"],
    ["forget", "personal", "--file", "f", "--artifact", "a"],
    ["correct", "personal", "--old-text", "a", "--new-text", "b", "--message", "m"],
    ["correct", "personal", "e", "--artifact", "a", "--old-text", "a", "--new-text", "b", "--message", "m"],
    ["keep-artifact", "personal", "-", "--title", "t", "--kind", "svg", "--description", "d", "--based-on", "{}"],
    ["undo", "personal", "e", "--dream", "d"],
    ["write", "personal", "{}", "--message", "why"],
    ["share", "a", "b", "--section", "one", "--section-file", "two"],
    ["instruct"],
    ["token", "--refresh-within", "-1"],
    ["search", "x", "--reason", "x"],
  ])
    assert.throws(() => parseArgs(argv, {}), UsageError, argv.join(" "));
});

test("stdin and JSON file sources", (t) => {
  const dir = mkdtempSync(join(tmpdir(), "reef-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const file = join(dir, "entries.json");
  writeFileSync(file, '[{"path":"note.md"}]');
  assert.deepEqual(call("write", "p", "@" + file, "--message", "m")[1].engrams, [{ path: "note.md" }]);
  const src = new URL("../src/args.js", import.meta.url);
  const run = spawnSync(
    process.execPath,
    [
      "--input-type=module",
      "-e",
      `import {parseArgs} from "${src.href}";console.log(parseArgs(["remember","-"],{}).command.args)`,
    ],
    { input: "café\n", encoding: "utf8" },
  );
  assert.equal(JSON.parse(run.stdout).fact, "café\n");
  const cli = fileURLToPath(new URL("../src/index.js", import.meta.url));
  const result = spawnSync(process.execPath, [cli, "token"], {
    env: { REEF_CONFIG_DIR: dir, REEF_ACCESS_TOKEN: "ignored" },
    encoding: "utf8",
  });
  assert.equal(result.status, 1);
  assert.equal(result.stdout, "");
  assert.equal(JSON.parse(result.stderr).error, "not_signed_in");
});

test("cached token refresh preserves refresh credentials and redacts errors", async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "reef-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const oauth = new CliOAuthProvider("https://example.test/mcp", new StateFile(join(dir, "state")));
  oauth.saveClientInformation({ client_id: "fixture" });
  oauth.saveTokens({ access_token: "old", token_type: "Bearer", refresh_token: "keep", expires_in: 30 });
  assert.deepEqual(await oauth.cachedToken(0), { token: "old" });
  const mock = t.mock.method(globalThis, "fetch", async (url: URL, init: RequestInit) => {
    assert.equal(String(url), "https://example.test/token");
    assert.equal(new URLSearchParams(String(init.body)).get("refresh_token"), "keep");
    return Response.json({ access_token: "fresh", token_type: "Bearer", expires_in: 300 });
  });
  assert.deepEqual(await oauth.cachedToken(60), { token: "fresh" });
  assert.equal(oauth.tokens()?.refresh_token, "keep");
  mock.mock.mockImplementation(async () => new Response("sensitive", { status: 401 }));
  assert.deepEqual(await oauth.cachedToken(600), { error: "not_signed_in" });
});

test("reset once, poll readiness and surface only safe fields", async (t) => {
  let polls = 0;
  const mock = t.mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    if (init.method === "POST") {
      assert.equal(url, "https://example.test/api/test-account/reset");
      return Response.json({ files: 2, private: "omit" });
    }
    return Response.json({ ready: ++polls === 2 });
  });
  const reset = () => resetTestAccount("https://example.test/mcp/", "dummy", 5, 0);
  const result = await reset();
  assert.ok("reset" in result && result.reset);
  assert.equal("private" in result, false);
  assert.equal(mock.mock.callCount(), 3);
  assert.deepEqual(await resetTestAccount("https://example.test/mcp", "dummy", 0), { error: "not_ready" });
  mock.mock.mockImplementation(async () => Response.json({ error: "forbidden" }, { status: 403 }));
  assert.deepEqual(await reset(), { error: "forbidden" });
  mock.mock.mockImplementation(async () => Response.json({ error: "details" }, { status: 500 }));
  assert.deepEqual(await reset(), { error: "server_error" });
});

test("explicit comments preserve text and thread actions", () => {
  assert.deepEqual(call("comment-artifact", "share:abc", "--version", "2", "--text", "Review", "--quote", "Passage"), [
    "comment_artifact", { reason: "", artifact: "share:abc", version: 2, text: "Review", quote: "Passage", action: "add" },
  ]);
  assert.deepEqual(call("comment-artifact", "share:abc", "--action", "resolve", "--comment", "thread"), [
    "comment_artifact", { reason: "", artifact: "share:abc", action: "resolve", comment: "thread" },
  ]);
});

test("storage flags are booleans and contribute is a named level", () => {
  const [, grant] = call("share-artifact", "team", "id", "--shows-data", "true");
  assert.equal(grant.shows_data, true);
  const [, recipient] = call("share-artifact", "team", "id", "--email", "reader@example.test", "--level", "contribute");
  assert.equal(recipient.level, "contribute");
  assert.throws(() => call("share-artifact", "team", "id", "--shows-data", "yes"), /true or false/);
});
