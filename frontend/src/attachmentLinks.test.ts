/** Stored-file links through the real markdown-it and DOMPurify pipeline. */
import { expect, test } from "bun:test";
import { renderMarkdown, renderMarkdownBlocks } from "./markdown";

function link(body: string, space = "team"): HTMLAnchorElement | null {
  const root = document.createElement("div");
  root.innerHTML = renderMarkdown(body, space);
  return root.querySelector("a");
}

test("a stored-file link uses the note's space-scoped download endpoint", () => {
  const anchor = link('[contract](attachments/abc-123 "Download contract")')!;
  expect(anchor.getAttribute("href")).toBe("/api/files/team/attachments/abc-123");
  expect(anchor.textContent).toBe("contract");
  expect(anchor.title).toBe("Download contract");
  expect(anchor.className).toBe("");
});

test("reference links and heading blocks use the same file rewrite", () => {
  const body = "# [contract][file]\n\n[contract][file]\n\n[file]: attachments/abc-123";
  const blocks = renderMarkdownBlocks(body, "team");
  expect(blocks).toHaveLength(2);
  for (const block of blocks) {
    expect(block.html).toContain('href="/api/files/team/attachments/abc-123"');
  }
});

test("file links use the image rule's literal per-segment encoding", () => {
  for (const key of [
    "report#draft?x=1", "nested/file", "%2e%2e/secret", "%2Fsecret", "a%5Cb", "100%25",
  ]) {
    const body = `[file](attachments/${key}) ![image](attachments/${key})`;
    const root = document.createElement("div");
    root.innerHTML = renderMarkdown(body, "my team?#");
    const href = root.querySelector("a")!.getAttribute("href")!;
    expect(href).toBe(
      root.querySelector("img")!.getAttribute("src")!.replace("/images/", "/files/"),
    );
    const url = new URL(href, "https://reef.test/app/s/team/engram/note.md");
    expect(url.pathname.startsWith("/api/files/my%20team%3F%23/attachments/")).toBe(true);
    expect(url.search).toBe("");
    expect(url.hash).toBe("");
  }
});

test("malformed attachment paths stay confined to the file endpoint", () => {
  for (const path of [
    "attachments/", "attachments/../secret", "attachments/./key",
    "attachments//key", "attachments/key/",
  ]) {
    expect(link(`[file](${path})`)!.getAttribute("href")).toBe(
      "/api/files/team/invalid",
    );
  }
});

test("ordinary links and wiki links keep their destinations", () => {
  for (const href of [
    "https://example.test/attachments/key", "//example.test/file",
    "mailto:a@example.test", "/attachments/key", "../note.md", "note.md",
    "#heading", "attachments-other/key",
  ]) {
    expect(link(`[link](${href})`)!.getAttribute("href")).toBe(href);
  }
  expect(link("[[attachments/note.md]]")!.getAttribute("href")).toBe(
    "/app/s/team/engram/attachments/note.md",
  );
  expect(link("[unsafe](javascript:alert(1))")).toBeNull();
  expect(link("`[code](attachments/key)`")).toBeNull();
});

test("an unrepresentable space cannot make a file link escape its endpoint", () => {
  for (const space of ["", ".", "..", "team/../../api"]) {
    expect(link("[file](attachments/key)", space)!.getAttribute("href")).toBeNull();
  }
});

test("a linked image keeps its image endpoint inside the file link", () => {
  const anchor = link("[![preview](attachments/picture)](attachments/file)")!;
  expect(anchor.getAttribute("href")).toBe("/api/files/team/attachments/file");
  expect(anchor.querySelector("img")!.getAttribute("src")).toBe(
    "/api/images/team/attachments/picture",
  );
});
