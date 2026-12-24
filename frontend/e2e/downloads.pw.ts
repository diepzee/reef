/**
 * Cross-engine browser verification of the Download menu (RUG-210, stage 4):
 * which formats each kind offers, which address a file is asked from, how a
 * refusal reads, and that an image or diagram becomes a real PNG here.
 */

import { readFileSync } from "node:fs";

import { expect, test, type Page } from "@playwright/test";

import { ViewerTestHarness, type TestArtifact } from "./server";

let harness: ViewerTestHarness;

test.beforeAll(async () => {
  harness = new ViewerTestHarness();
  await harness.start();
});

test.afterAll(async () => {
  await harness.stop();
});

test.beforeEach(() => {
  harness.resetLogs();
  harness.resetShares();
  harness.viewOriginEnabled = true;
  harness.keepPlaceholderRaw = false;
  harness.artifacts.clear();
});

async function open(page: Page, kind: TestArtifact["artifact_kind"], source: string) {
  harness.setArtifact({
    id: "a-1",
    space: "personal",
    title: "Mine",
    description: "Something",
    artifact_kind: kind,
    source,
    version: 7,
    updated_at: "2026-12-24T10:00:00Z",
  });
  await page.goto(`${harness.appOrigin}/app/s/personal/artifact/a-1`);
  await page.locator(".artifact-download summary").click();
}

async function save(page: Page, label: string): Promise<{ name: string; bytes: Buffer }> {
  const waiting = page.waitForEvent("download");
  await page.locator(".artifact-download-menu").getByRole("button", { name: label }).click();
  const file = await waiting;
  return { name: file.suggestedFilename(), bytes: readFileSync(await file.path()) };
}

/** Decode a PNG in the page: its size, and how many pixels are not white. */
async function look(page: Page, bytes: Buffer) {
  expect(bytes.subarray(1, 4).toString()).toBe("PNG");
  return page.evaluate(async (encoded) => {
    const image = new Image();
    image.src = `data:image/png;base64,${encoded}`;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = image.naturalWidth;
    canvas.height = image.naturalHeight;
    const context = canvas.getContext("2d")!;
    context.drawImage(image, 0, 0);
    const data = context.getImageData(0, 0, canvas.width, canvas.height).data;
    let drawn = 0;
    for (let at = 0; at < data.length; at += 4) {
      if (data[at]! + data[at + 1]! + data[at + 2]! < 700) drawn += 1;
    }
    return { width: canvas.width, height: canvas.height, drawn };
  }, bytes.toString("base64"));
}

test("each kind offers its own formats, and asks for the version on the page", async ({ page }) => {
  const offered: Record<string, string[]> = {
    markdown: ["Word", "PDF", "Source text"],
    slides: ["PowerPoint", "PDF", "Source text"],
    sheet: ["Excel", "CSV, without formulas", "Source text"],
    svg: ["Image (PNG)", "Source text"],
    mermaid: ["Image (PNG)", "Source text"],
    html: ["Source text"],
    react: ["Source text"],
  };
  for (const [kind, labels] of Object.entries(offered)) {
    await open(page, kind as TestArtifact["artifact_kind"], "x");
    await expect(page.locator(".artifact-download-menu button")).toHaveText(labels);
  }
  await open(page, "markdown", "# Hello");
  expect((await save(page, "Word")).name).toBe("artifact-v7.docx");
  expect(harness.exportQueries).toEqual(["?format=docx&version=7"]);
});

test("a refusal is explained and the menu keeps working", async ({ page }) => {
  await open(page, "sheet", "a,=WEBSERVICE(1)");
  harness.exportRefusal = "export_formula";
  await page.getByRole("button", { name: "Excel" }).click();
  await expect(page.getByRole("alert")).toContainText("has a formula");
  harness.exportRefusal = null;
  await page.locator(".artifact-download summary").click();
  expect((await save(page, "Source text")).name).toBe("artifact-v7.txt");
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("someone it is shared with downloads the shared version", async ({ page }) => {
  harness.sharedWithMe.set("sh-1", {
    share_id: "sh-1",
    title: "Theirs",
    description: "Doc",
    kind: "markdown",
    source: "# Hi",
    version: 3,
    created_at: "2026-12-24T10:00:00Z",
    level: "view",
  });
  await page.goto(`${harness.appOrigin}/app/shared/sh-1`);
  await page.locator(".artifact-download summary").click();
  await save(page, "PDF");
  expect(harness.exportQueries).toEqual(["?format=pdf"]);
});

test("an image becomes a PNG, runs nothing and loads nothing", async ({ page }) => {
  await open(
    page,
    "svg",
    `<svg viewBox="0 0 100 50"><rect width="50" height="50" fill="black"/>` +
      `<image href="${harness.sinkOrigin}/leak.png" width="9" height="9"/>` +
      `<script>window.__ran = 1</script></svg>`,
  );
  const file = await save(page, "Image (PNG)");
  expect(file.name).toBe("artifact-v7.png");
  const seen = await look(page, file.bytes);
  expect([seen.width, seen.height]).toEqual([200, 100]);
  expect(seen.drawn).toBeGreaterThan(9_000);
  expect(await page.evaluate(() => "__ran" in window)).toBe(false);
  expect(harness.sinkRequests).toEqual([]);
});

test("a diagram becomes a PNG with its text, and leaves no frame behind", async ({ page }) => {
  await open(page, "mermaid", "graph TD\n  A[Demolition] --> B[Plumbing]\n  B --> C[Tiles]");
  await expect(page.locator("iframe")).toHaveCount(1);
  const before = await look(page, (await save(page, "Image (PNG)")).bytes);
  expect(before.width).toBeGreaterThan(150);
  expect(before.height).toBeGreaterThan(300);
  // Without its words the same diagram has fewer dark pixels.
  await open(page, "mermaid", "graph TD\n  A[.] --> B[.]\n  B --> C[.]");
  const bare = await look(page, (await save(page, "Image (PNG)")).bytes);
  expect(before.drawn).toBeGreaterThan(bare.drawn);
  await expect(page.locator("iframe")).toHaveCount(1);
});

test("a diagram with a mistake says so", async ({ page }) => {
  await open(page, "mermaid", "graph TD\n  A[");
  await page.getByRole("button", { name: "Image (PNG)" }).click();
  await expect(page.locator(".artifact-download").getByRole("alert")).toContainText("Could not make");
});
