/** Artifacts in the folders of their space, on the pages that show and move them. */

import { expect, test, type Page } from "@playwright/test";

import { ViewerTestHarness } from "./server";

let harness: ViewerTestHarness;

test.beforeAll(async () => {
  harness = new ViewerTestHarness();
  await harness.start();
});

test.afterAll(async () => {
  await harness.stop();
});

const PATHS: Record<string, string> = { trips: "Trips", rome: "Trips/Rome with the whole family and the neighbours in May" };

/** Serve one space whose artifacts really move, and one file in "Trips/Rome". */
async function serve(page: Page): Promise<void> {
  const place: Record<string, string | null> = { route: null, budget: null };
  const folder = (id: string | null) =>
    id && { id, path: PATHS[id], name: PATHS[id]!.split("/").at(-1) };
  const within = (id: string) =>
    Object.values(place).filter((at) => at && PATHS[at]!.startsWith(PATHS[id]!)).length;
  await page.route("**/api/folders", (route) =>
    route.fulfill({
      json: {
        spaces: [{
          space: "personal", writable: true, total_files: 1, unsorted_files: 0, total_artifacts: 2,
          unsorted_artifacts: Object.values(place).filter((at) => at === null).length,
          folders: Object.keys(PATHS).map((id) => ({
            ...folder(id), parent_id: id === "rome" ? "trips" : null, depth: id === "rome" ? 2 : 1,
            file_count: id === "rome" ? 1 : 0, total_file_count: 1,
            artifact_count: 0, total_artifact_count: within(id),
          })),
        }],
      },
    }),
  );
  await page.route("**/api/artifacts", (route) =>
    route.fulfill({
      json: {
        artifacts: Object.entries(place).map(([id, at]) => ({
          space: "personal", artifact: id, artifact_kind: "markdown", version: 1,
          title: id === "route" ? "Route through Rome" : "Travel budget",
          description: "For the trip in May", updated_at: "2026-12-24T07:08:29", folder: folder(at),
        })),
      },
    }),
  );
  await page.route("**/api/artifacts/move", (route) => {
    const { artifacts, folder_id } = route.request().postDataJSON();
    for (const id of artifacts) place[id] = folder_id;
    return route.fulfill({ json: { moved: artifacts.length, folder: folder(folder_id) } });
  });
  await page.route("**/api/files?*", (route) =>
    route.fulfill({
      json: {
        total: 1, spaces: ["personal"], files: [{
          space: "personal", key: "attachments/tickets", filename: "tickets.pdf", mime: "application/pdf",
          size: 1200, description: "", added: "2026-12-16T10:00:00", text_status: "read", pages: 1,
          engram: null, dropped: false, folder: folder("rome"),
        }],
      },
    }),
  );
}

/** Nothing sticks out sideways, however long a folder's name is. */
async function noOverflow(page: Page): Promise<void> {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  for (const row of await page.locator(".page-row, .files-row").all()) {
    expect(await row.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  }
}

/** Open every menu in turn; each must fit on the screen. */
async function menusFit(page: Page): Promise<void> {
  for (const button of await page.locator(".files-page .menu-button[aria-haspopup]").all()) {
    await button.click();
    const box = (await page.getByRole("menu").boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(page.viewportSize()!.width);
    await page.keyboard.press("Escape");
    await expect(button).toBeFocused();
  }
}

for (const width of [1280, 390]) {
  test(`artifacts move together and show beside the files of the folder, ${width} wide`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 });
    await serve(page);
    await page.goto(`${harness.appOrigin}/app/artifacts`);
    await page.getByLabel("Select Route through Rome").check();
    await page.getByLabel("Select Travel budget").check();
    await page.getByRole("button", { name: "Move to…" }).click();
    await page.getByLabel("Destination folder").selectOption({ label: PATHS.rome! });
    await page.getByRole("button", { name: "Move", exact: true }).click();
    await expect(page.locator(".page-row-when").first()).toContainText("Trips/Rome");
    await noOverflow(page);
    await menusFit(page);
    const title = page.locator("h1 .menu-button-text");
    expect(await title.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
    await page.screenshot({ path: info.outputPath("artifacts.png") });

    await page.getByRole("button", { name: "All artifacts, choose folder" }).click();
    await expect(page.getByRole("menuitemradio", { name: "Not in a folder (0)" })).toBeVisible();
    await page.getByRole("menuitemradio", { name: "Trips (2)" }).click();
    await expect(page).toHaveURL(/folder=trips/);
    await page.reload();
    await expect(page.getByRole("link", { name: /Travel budget/ })).toBeVisible();

    await page.goto(`${harness.appOrigin}/app/files?space=personal&folder=trips`);
    const section = page.getByRole("region", { name: "Artifacts in this folder" });
    await expect(section.getByRole("link")).toHaveCount(2);
    await expect(page.getByText("tickets.pdf").first()).toBeVisible();
    await page.screenshot({ path: info.outputPath("files.png") });
    await noOverflow(page);
    await menusFit(page);
  });
}

test("a tick box waits for the pointer, the keyboard, or another tick", async ({ page, browserName }) => {
  await serve(page);
  await page.goto(`${harness.appOrigin}/app/artifacts`);
  const [first, second] = [page.getByLabel("Select Route through Rome"), page.getByLabel("Select Travel budget")];
  await expect(first).toHaveCSS("opacity", "0");
  await page.getByRole("link", { name: /Route through Rome/ }).hover();
  await expect(first).toHaveCSS("opacity", "1");
  await page.mouse.move(0, 0);
  await expect(first).toHaveCSS("opacity", "0");
  // From the last control before the list, Tab reaches the fold button and then the box.
  await page.locator(".list-group-head button").first().focus();
  // Safari only stops at tick boxes with Option held, unless its settings say otherwise.
  await page.keyboard.press(browserName === "webkit" ? "Alt+Tab" : "Tab");
  await expect(first).toBeFocused();
  await expect(first).toHaveCSS("opacity", "1");
  await page.keyboard.press("Space");
  await expect(second).toHaveCSS("opacity", "1");
});

test("an artifact is dragged onto a folder above the list", async ({ page }) => {
  await serve(page);
  await page.goto(`${harness.appOrigin}/app/artifacts?space=personal`);
  const trips = page.getByRole("navigation", { name: "Folders of personal" }).getByTitle("Trips", { exact: true });
  await expect(trips).toContainText("0");
  await page.getByRole("listitem").filter({ hasText: "Travel budget" }).dragTo(trips);
  await expect(trips).toContainText("1");
  await noOverflow(page);
});
