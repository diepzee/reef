import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync, truncateSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { parseArgs } from "../src/args.js";
import { uploadFile } from "../src/upload.js";

test("large named uploads bypass base64 encoding", (t) => {
  const dir = mkdtempSync(join(tmpdir(), "reef-large-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const file = join(dir, "original.mp4");
  writeFileSync(file, "original");
  truncateSync(file, 25_000_001);
  const { command } = parseArgs(["store-file", "personal", file, "--description", "Original", "--tag", "archive"], {});
  assert.equal(command.kind, "upload");
  assert.equal(command.file, file);
  assert.equal(command.fields.mime, "video/mp4");
  assert.deepEqual(command.fields.tags, ["archive"]);
  assert.equal(command.fields.data_base64, undefined);
});

test("binary upload keeps file bytes, metadata and the result shape", async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "reef-binary-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const file = join(dir, "original.bin");
  writeFileSync(file, "original bytes");
  let calls = 0;
  const fetcher: typeof fetch = async (input, init) => {
    calls++;
    assert.equal(String(input), "https://example.test/api/uploads/personal");
    assert.equal(new Headers(init?.headers).get("authorization"), "Bearer token");
    assert.equal(init?.redirect, "error");
    const form = init?.body as FormData;
    assert.equal(await (form.get("file") as File).text(), "original bytes");
    assert.equal(form.get("description"), "An original");
    assert.equal(form.get("folder"), "Work/Originals");
    assert.deepEqual(form.getAll("tags"), ["work", "original"]);
    return Response.json({ size: 14, status: "ready" });
  };
  const result = await uploadFile("https://example.test/mcp", "token", file, {
    space: "personal", mime: "application/octet-stream", description: "An original",
    folder: "Work/Originals", tags: ["work", "original"],
  }, fetcher);
  assert.equal(calls, 1);
  assert.equal(result.is_error, false);
  assert.equal(result.data.size, 14);
});

test("a failed upload is not retried automatically", async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "reef-failure-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const file = join(dir, "original.bin");
  writeFileSync(file, "original bytes");
  let calls = 0;
  const fetcher: typeof fetch = async () => { calls++; return Response.json({ detail: "Reef keeps files of at most 100,000,000 bytes." }, { status: 400 }); };
  await assert.rejects(uploadFile("https://example.test/mcp", "token", file, {
    space: "personal", mime: "application/octet-stream", description: "An original",
  }, fetcher), /100,000,000 bytes.*HTTP 400/);
  assert.equal(calls, 1);
});
