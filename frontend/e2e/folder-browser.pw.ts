/** Expandable containment stays usable with real browser focus, touch and pagination. */
import { expect, test, type Page } from "@playwright/test";
import { ViewerTestHarness } from "./server";
import type { FileFolder } from "../src/useFolders";
let harness: ViewerTestHarness;
test.beforeAll(async () => { harness = new ViewerTestHarness(); await harness.start(); });
test.afterAll(async () => { await harness.stop(); });

const folder = (id: string, name: string, parent_id: string | null, path: string, count = 0): FileFolder => ({
  id, name, parent_id, path, depth: path.split("/").length,
  file_count: count, total_file_count: count, artifact_count: 0, total_artifact_count: 0,
  engram_count: 0, total_engram_count: 0,
});
const folders = [
  folder("house", "House", null, "House", 52),
  folder("contracts", "Contracts and insurance", "house", "House/Contracts and insurance", 1),
  folder("archive", "Earlier years", "contracts", "House/Contracts and insurance/Earlier years"),
  folder("empty", "Travel plans, tickets and useful things to keep for the next adventure", null, "Travel plans"),
];
function file(id: string, filename: string, folderId: string | null) {
  const place = folders.find((f) => f.id === folderId);
  return { kind: "file", match: null, page: null, file: {
    space: "personal", key: id, filename, mime: "text/plain", size: 1200, description: "",
    added: "2026-12-29T10:00:00Z", text_status: "read", pages: 1, engram: null, dropped: false,
    tags: ["home"], folder: place ? { id: place.id, path: place.path, name: place.name } : null,
  } };
}
const rows = [file("loose", "Shopping list.txt", null), file("policy", "Insurance policy.txt", "contracts"),
  ...Array.from({ length: 51 }, (_, n) => file(`receipt-${n}`, `Receipt ${String(n + 1).padStart(2, "0")}.txt`, "house"))];
async function fixture(page: Page, deep = false) {
  const tree = deep ? [...folders,
    folder("old", "2025", "archive", "House/Contracts and insurance/Earlier years/2025"),
    folder("copies", "Copies", "old", "House/Contracts and insurance/Earlier years/2025/Copies"),
  ] : folders;
  const asked: URLSearchParams[] = [];
  let fail = false;
  await page.route("**/api/spaces/personal/settings", (route) => route.fulfill({ json: { allow_outside_model: false, is_owner: true } }));
  await page.route("**/api/folders", (route) => route.fulfill({ json: { spaces: [{
    space: "personal", writable: true, folders: tree,
    total_files: 53, unsorted_files: 1, total_artifacts: 0, unsorted_artifacts: 0, total_engrams: 0, unsorted_engrams: 0,
  }] } }));
  await page.route("**/api/items?*", (route) => {
    const p = new URL(route.request().url()).searchParams;
    asked.push(p);
    if (fail && p.get("folder") === "contracts") return route.fulfill({ status: 503, json: { error: "unavailable", detail: "Try again soon." } });
    const matched = rows.filter((item) => p.get("q") ? item.file.filename.includes("Insurance")
      : p.get("scope") === "direct" ? item.file.folder?.id === (p.get("folder") || undefined) : true);
    const offset = Number(p.get("offset") ?? 0), limit = Number(p.get("limit") ?? 50);
    return route.fulfill({ json: { total: matched.length, kind_counts: { file: matched.length, artifact: 0, engram: 0 }, items: matched.slice(offset, offset + limit) } });
  });
  await page.route("**/api/files/text?*", (route) => route.fulfill({ json: { page: 1, pages: 1, text: "A sample document for the folder browser." } }));
  return { asked, failure: (next: boolean) => { fail = next; } };
}
const house = (page: Page) => page.getByRole("button", { name: /^House, 52/ });
const contracts = (page: Page) => page.getByRole("button", { name: /^Contracts and insurance, 1/ });

for (const width of [390, 1280]) for (const theme of ["light", "dark"]) {
  test(`folder browsing, ${width}px ${theme}`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    await page.addInitScript((theme) => localStorage.setItem("reef-theme", theme), theme);
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    const state = await fixture(page);
    await page.goto(`${harness.appOrigin}/app/s/personal`);
    await expect(page.getByTitle("Shopping list.txt")).toBeVisible();
    expect(state.asked.every((p) => p.get("scope") === "direct" && !p.has("folder"))).toBe(true);
    await page.screenshot({ path: testInfo.outputPath(`folders-collapsed-${width}-${theme}.png`), fullPage: true, animations: "disabled" });
    await house(page).focus();
    await page.keyboard.press("Enter");
    await expect(page.getByTitle("Receipt 01.txt")).toBeVisible();
    await expect(page.getByTitle("Receipt 51.txt")).toHaveCount(0);
    await contracts(page).click();
    await expect(page.getByTitle("Insurance policy.txt")).toBeVisible();
    await page.getByRole("button", { name: /^Earlier years, 0/ }).click();
    await expect(page.getByText("This folder is empty.")).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const box = await house(page).boundingBox();
    expect(box!.height).toBeGreaterThanOrEqual(44);
    await page.screenshot({ path: testInfo.outputPath(`folders-expanded-${width}-${theme}.png`), fullPage: false, animations: "disabled" });
    // Each branch owns its pagination; descendants must appear only once.
    await page.getByRole("button", { name: "Show more", exact: true }).click();
    await expect(page.getByTitle("Receipt 51.txt")).toBeVisible();
    await expect(page.getByTitle("Insurance policy.txt")).toHaveCount(1);
    expect(state.asked.some((p) => p.get("folder") === "house" && p.get("offset") === "50")).toBe(true);
    await house(page).click();
    await expect(page.getByTitle("Receipt 01.txt")).toHaveCount(0);
    await house(page).click();
    await expect(page.getByTitle("Insurance policy.txt")).toBeVisible();
    await page.reload();
    await expect(contracts(page)).toHaveAttribute("aria-expanded", "true");
    await expect(page.getByTitle("Insurance policy.txt")).toBeVisible();
    await page.getByRole("searchbox", { name: "Search personal" }).fill("Insurance");
    await expect(house(page)).toHaveCount(0);
    await expect(page.getByTitle("Insurance policy.txt")).toBeVisible();
    await expect(page.locator(".item-folder")).toContainText("House/Contracts and insurance");
    await page.getByRole("searchbox").fill("");
    await expect(contracts(page)).toHaveAttribute("aria-expanded", "true");
    await page.getByRole("button", { name: "Collapse all" }).click();
    await expect(house(page)).toHaveAttribute("aria-expanded", "false");
    await page.getByRole("button", { name: /^Travel plans/ }).click();
    await expect(page.getByText("This folder is empty.")).toBeVisible();
    expect(errors).toEqual([]);
  });
}

test("branch retry, focus link and the single preview", async ({ page }) => {
  const state = await fixture(page);
  await page.goto(`${harness.appOrigin}/app/s/personal`);
  await house(page).click();
  state.failure(true);
  await contracts(page).click();
  await expect(page.getByRole("alert").filter({ hasText: "Try again soon" })).toBeVisible();
  state.failure(false);
  await page.getByRole("button", { name: "Try again" }).click();
  await page.getByTitle("Insurance policy.txt").click();
  await expect(page.locator("#file-preview")).toHaveCount(1);
  await page.getByTitle("Receipt 01.txt").click();
  await expect(page.locator("#file-preview")).toHaveCount(1);
  await expect(page.locator("#file-preview")).toContainText("Receipt 01.txt");
  await page.keyboard.press("Escape");
  await expect(page.locator("#file-preview")).toHaveCount(0);
  await page.getByRole("link", { name: "Open Contracts and insurance", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Contracts and insurance" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Back to" })).toContainText("House");
});

test("touch and reduced motion keep deep folders usable", async ({ browser, browserName }) => {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true,
    isMobile: browserName !== "firefox", reducedMotion: "reduce" });
  const page = await context.newPage();
  try {
    await fixture(page, true);
    await page.goto(`${harness.appOrigin}/app/s/personal`);
    for (const name of [/^House,/, /^Contracts and insurance,/, /^Earlier years,/, /^2025,/, /^Copies,/]) {
      await page.getByRole("button", { name }).tap();
    }
    await expect(page.getByText("This folder is empty.")).toBeVisible();
    expect(await page.locator(".folder-chevron").first().evaluate((el) => parseFloat(getComputedStyle(el).transitionDuration))).toBeLessThanOrEqual(0.001);
    const earlier = await page.getByRole("button", { name: /^Earlier years,/ }).boundingBox();
    const copies = await page.getByRole("button", { name: /^Copies,/ }).boundingBox();
    expect(copies!.x).toBe(earlier!.x);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.getByRole("button", { name: "Collapse all" }).tap();
    await expect(house(page)).toHaveAttribute("aria-expanded", "false");
  } finally { await context.close(); }
});
