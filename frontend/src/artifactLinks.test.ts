/** Links to artifacts through the real markdown-it and DOMPurify pipeline. */
import { expect, test } from "bun:test";
import { renderMarkdown, renderMarkdownBlocks } from "./markdown";

const ID = "96b5e839-0810-4f0d-9a8b-022c690728bb";

function link(body: string, space = "team"): HTMLAnchorElement | null {
  const root = document.createElement("div");
  root.innerHTML = renderMarkdown(body, space);
  return root.querySelector("a");
}

test("an artifact link opens the artifact's page in the engram's own space", () => {
  const anchor = link(`[Monthly costs](artifact/${ID} "The chart")`, "my team")!;
  expect(anchor.getAttribute("href")).toBe(`/app/s/my%20team/artifact/${ID}`);
  expect(anchor.textContent).toBe("Monthly costs");
  expect(anchor.title).toBe("The chart");
  // The class makes a click stay inside the app.
  expect(anchor.className).toBe("wikilink");
});

test("reference links, capitals and headings work too", () => {
  const body = `# [chart][1]\n\n[chart][1]\n\n[1]: artifact/${ID.toUpperCase()}`;
  const blocks = renderMarkdownBlocks(body, "team");
  expect(blocks).toHaveLength(2);
  for (const block of blocks) {
    expect(block.html).toContain(`href="/app/s/team/artifact/${ID}"`);
  }
});

test("anything but an id after artifact/ is left alone", () => {
  for (const target of [
    "artifact/", "artifact/x", `artifact/${ID}/..`, `artifact/${ID}?a`,
    `https://example.com/artifact/${ID}`,
  ]) {
    const anchor = link(`[a](${target})`)!;
    expect(anchor.getAttribute("href")).toBe(target);
    expect(anchor.className).toBe("");
  }
});

test("a space whose name cannot be in an address gives no link", () => {
  for (const space of ["", ".", "..", "a/b"]) {
    expect(link(`[a](artifact/${ID})`, space)!.hasAttribute("href")).toBe(false);
  }
});
