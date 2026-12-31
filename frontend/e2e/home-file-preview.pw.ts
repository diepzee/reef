/** Synthetic browser contracts; server authorization is covered in pytest. */
import { expect, test, type Page } from "@playwright/test";
import { ViewerTestHarness } from "./server";
let harness: ViewerTestHarness;
test.beforeAll(async () => { harness = new ViewerTestHarness(); await harness.start(); });
test.afterAll(async () => { await harness.stop(); });
const file = { kind: "file", space: "personal", key: "attachments/synthetic-exact-key", filename: "Synthetic notes.txt", mime: "text/plain" };
const note = { kind: "engram", space: "personal", path: "decision.md", title: "Synthetic decision" };
async function home(page: Page, empty = false) {
  await page.route("**/api/home?*", route => route.fulfill({ json: {
    news: {changes: [], more: 0, dreams: null, week: false},
    often: empty ? [] : [{...file, uses: 2}, {...note, uses: 3}],
    threads: empty ? [] : [{client: "claude", at: new Date().toISOString(), items: [{...file, change: null}, {...note, change: null}]}],
    counts: {total: empty ? 0 : 2, new: empty ? 0 : 2, unused: 0},
  }}));
}
for (const width of [1280, 390]) {
  test(`Home preview uses fresh status and keyboard close, ${width}`, async ({page}, info) => {
    await page.setViewportSize({width, height: 900}); await home(page);
    let status = "read";
    await page.route("**/api/files/metadata?*", route => {
      const params = new URL(route.request().url()).searchParams;
      expect(params.get("space")).toBe(file.space); expect(params.get("key")).toBe(file.key);
      return route.fulfill({json: {...file, filename: "Current name.txt", size: 20, description: "Synthetic source", added: new Date().toISOString(), text_status: status, pages: status === "read" ? 1 : 0, engram: null, dropped: false}});
    });
    await page.route("**/api/files/text?*", route => route.fulfill({json: {page: 1, pages: status === "read" ? 1 : 0, text: status === "read" ? "Synthetic west-door decision." : ""}}));
    await page.goto(`${harness.appOrigin}/app`);
    const trigger = page.getByRole("region", {name: "You keep coming back to"}).getByRole("button", {name: /Synthetic notes/});
    for (const [next, label] of [["read","Read"],["waiting","Waiting to be read"],["unreadable","Could not be read"]]) {
      status = next!; await trigger.focus(); await page.keyboard.press("Enter");
      const panel = page.getByRole("complementary", {name: "Preview of Current name.txt"});
      await expect(panel).toBeVisible(); await expect(panel.getByText(label!, {exact: true})).toBeVisible();
      const close = panel.getByRole("button", {name: "Close preview"}); await expect(close).toBeFocused();
      const original = panel.getByRole("link", {name: "Open file"});
      await expect(original).toHaveAttribute("href", `/api/files/personal/${file.key}`);
      await expect(original).toHaveAttribute("target", "_blank");
      if (width === 390) {
        await page.keyboard.press("Shift+Tab"); await expect(original).toBeFocused();
        await page.keyboard.press("Tab"); await expect(close).toBeFocused();
      }
      if (status === "read") await expect(panel.getByText("Synthetic west-door decision.")).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await page.screenshot({path: info.outputPath(`home-file-${status}-${width}.png`)});
      await page.keyboard.press("Escape"); await expect(panel).toHaveCount(0); await expect(trigger).toBeFocused();
    }
    await expect(page.getByRole("link", {name: /Engram: Synthetic decision/}).first()).toHaveAttribute("href", "/app/s/personal/engram/decision.md");
    await expect(page.getByRole("link", {name: "2 new things"})).toBeVisible();
  });
  test(`removed and inaccessible files clear current preview, ${width}`, async ({page}) => {
    await page.setViewportSize({width, height: 900}); await home(page);
    let denied = false;
    await page.route("**/api/files/metadata?*", route => denied
      ? route.fulfill({status: 404, json: {error: "not_found"}})
      : route.fulfill({json: {...file, size: 20, description: "Synthetic source", added: new Date().toISOString(), text_status: "read", pages: 1, engram: null, dropped: false}}));
    await page.route("**/api/files/text?*", route => route.fulfill({json: {page: 1, pages: 1, text: "Synthetic private passage"}}));
    await page.goto(`${harness.appOrigin}/app`);
    const trigger = page.getByRole("region", {name: "You keep coming back to"}).getByRole("button", {name: /Synthetic notes/});
    await trigger.click(); await expect(page.getByText("Synthetic private passage")).toBeVisible();
    denied = true; await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(page.getByRole("alert")).toHaveText("This file is unavailable or you no longer have access.");
    await expect(page.getByText("Synthetic private passage")).toHaveCount(0);
    await expect(page.getByRole("link", {name: "Open file"})).toHaveCount(0);
    await page.getByRole("button", {name: "Close preview"}).click(); await expect(trigger).toBeFocused();
    await trigger.click(); await expect(page.getByRole("alert")).toBeVisible();
    await page.keyboard.press("Escape"); await expect(trigger).toBeFocused();
  });
  test(`empty Home still offers add and connect, ${width}`, async ({page}) => {
    await page.setViewportSize({width, height: 900}); await home(page, true);
    await page.goto(`${harness.appOrigin}/app`);
    await expect(page.getByText("Nothing here yet.", {exact: false})).toBeVisible();
    await expect(page.getByRole("link", {name: "Connect an assistant", exact: true})).toBeVisible();
    await expect(page.getByRole("link", {name: "Add files", exact: true})).toBeVisible();
    await expect(page.getByRole("complementary")).toHaveCount(0);
  });
}
