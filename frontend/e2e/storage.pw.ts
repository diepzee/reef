/** Owner usage stays readable on phone and desktop, including failure and full states. */
import { expect, test } from "@playwright/test";
import { ViewerTestHarness } from "./server";
let harness: ViewerTestHarness;
test.beforeAll(async () => { harness = new ViewerTestHarness(); await harness.start(); });
test.afterAll(async () => { await harness.stop(); });
for (const width of [390, 1280]) {
  test(`storage usage and retry, ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    await page.route("**/api/me/devices", (route) => route.fulfill({ json: { devices: [] } }));
    let fail = true;
    await page.route("**/api/me/storage", (route) => route.fulfill(fail
      ? { status: 503, json: { error: "unavailable" } }
      : { json: { used_bytes: 660_000_000, limit_bytes: 5_000_000_000, remaining_bytes: 4_340_000_000 } }));
    await page.goto(`${harness.appOrigin}/app/settings`);
    const storage = page.getByRole("region", { name: "Storage", exact: true });
    await expect(storage.getByRole("alert")).toContainText("could not be loaded");
    fail = false;
    await storage.getByRole("button", { name: "Retry storage" }).click();
    await expect(storage).toContainText("0.66 GB of 5 GB used");
    await expect(storage.getByRole("meter")).toHaveAttribute("value", "660000000");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await page.screenshot({ path: testInfo.outputPath(`storage-${width}.png`), fullPage: true });
  });
}
test("full and over-limit accounts keep device settings available", async ({ page }) => {
  await page.route("**/api/me/devices", (route) => route.fulfill({ json: { devices: [] } }));
  await page.route("**/api/me/storage", (route) => route.fulfill({ json: { used_bytes: 6_000_000_000, limit_bytes: 5_000_000_000, remaining_bytes: 0 } }));
  await page.goto(`${harness.appOrigin}/app/settings`);
  await expect(page.getByText("6 GB of 5 GB used")).toBeVisible();
  await expect(page.getByText(/Your storage is full/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Device access" })).toBeVisible();
});
