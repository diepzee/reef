/** Files and artifacts in the folders of their space, on the page that shows and moves them. */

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

/** Serve one space with an engram, artifacts that really move, and one file in "Trips/Rome". */
async function serve(page: Page): Promise<void> {
  const place: Record<string, string | null> = { route: null, budget: null };
  let noteAt: string | null = null;
  let ticketAt: string | null = "rome";
  const folder = (id: string | null) =>
    id && { id, path: PATHS[id], name: PATHS[id]!.split("/").at(-1) };
  const within = (id: string) =>
    Object.values(place).filter((at) => at && PATHS[at]!.startsWith(PATHS[id]!)).length;
  await page.route("**/api/folders", (route) =>
    route.fulfill({
      json: {
        spaces: [{
          space: "personal", writable: true, total_files: 1, unsorted_files: ticketAt === null ? 1 : 0, total_artifacts: 2,
          total_engrams: 1, unsorted_engrams: noteAt === null ? 1 : 0,
          unsorted_artifacts: Object.values(place).filter((at) => at === null).length,
          folders: Object.keys(PATHS).map((id) => ({
            ...folder(id), parent_id: id === "rome" ? "trips" : null, depth: id === "rome" ? 2 : 1,
            file_count: ticketAt === id ? 1 : 0, total_file_count: ticketAt && PATHS[ticketAt]!.startsWith(PATHS[id]!) ? 1 : 0,
            engram_count: noteAt === id ? 1 : 0, total_engram_count: noteAt && PATHS[noteAt]!.startsWith(PATHS[id]!) ? 1 : 0,
            artifact_count: 0, total_artifact_count: within(id),
          })),
        }],
      },
    }),
  );
  await page.route("**/api/items/move", (route) => {
    const { refs, folder_id } = route.request().postDataJSON();
    for (const ref of refs) {
      if (ref.includes("/artifact/")) place[ref.split("/artifact/")[1]] = folder_id;
      if (ref === "personal/travel/rome.md") noteAt = folder_id;
      if (ref === "personal/file/attachments/tickets") ticketAt = folder_id;
    }
    return route.fulfill({ json: { moved: refs.length, folder: folder(folder_id) } });
  });
  await page.route("**/api/items?*", (route) => {
    const asked = new URL(route.request().url()).searchParams;
    const at = asked.get("folder");
    const inside = (folder: string | null) => asked.get("scope") === "direct"
      ? folder === (at === "unsorted" ? null : at)
      : !at || (at === "unsorted" ? folder === null : folder !== null && PATHS[folder]!.startsWith(PATHS[at]!));
    const artifacts = Object.entries(place).filter(([, folder]) => inside(folder)).map(([id, folder_id]) => ({
      kind: "artifact", match: null, page: null,
      artifact: {
        space: "personal", artifact: id, artifact_kind: "markdown", version: 1,
        title: id === "route" ? "Route through Rome" : "Travel budget",
        description: "For the trip in May", updated_at: "2026-12-24T07:08:29", folder: folder(folder_id),
      },
    }));
    const tickets = {
      kind: "file", match: null, page: null,
      file: {
        space: "personal", key: "attachments/tickets", filename: "tickets.pdf", mime: "application/pdf",
        size: 1200, description: "", added: "2026-12-16T10:00:00", text_status: "read", pages: 1,
        engram: null, dropped: false, folder: folder(ticketAt),
      },
    };
    const note = {
      kind: "engram", match: null, page: null,
      engram: {
        space: "personal", path: "travel/rome.md", title: "What to see in Rome", tags: ["travel", "rome"],
        description: "Everything people told us about Rome, from the best ice cream to the quiet museums",
        updated: "2026-12-10T10:00:00", folder: folder(noteAt),
      },
    };
    const items = [...artifacts, ...(inside(ticketAt) ? [tickets] : []), ...(inside(noteAt) ? [note] : [])];
    const kind_counts = { engram: inside(noteAt) ? 1 : 0, artifact: artifacts.length, file: inside(ticketAt) ? 1 : 0 };
    return route.fulfill({ json: { total: items.length, kind_counts, items } });
  });
}

/** Nothing sticks out sideways, however long a folder's name is. */
async function noOverflow(page: Page): Promise<void> {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  for (const row of await page.locator(".item").all()) {
    expect(await row.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  }
}

/** Open every menu in turn; each must fit on the screen. */
async function menusFit(page: Page): Promise<void> {
  for (const button of await page.locator("main .menu-button[aria-haspopup]").all()) {
    await button.click();
    const box = (await page.getByRole("menu").boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(page.viewportSize()!.width);
    await page.keyboard.press("Escape");
    await expect(button).toBeFocused();
  }
}

for (const width of [1280, 390]) {
  test(`things move together and show in their folder, ${width} wide`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 });
    await serve(page);
    await page.goto(`${harness.appOrigin}/app/s/personal`);
    await expect(page.getByRole("link", { name: /What to see in Rome/ })).toBeVisible();
    // A flat search can select across folders; browsing selects within a branch.
    await page.getByRole("searchbox").fill("Rome");
    await page.getByLabel("Select tickets.pdf").waitFor();
    await page.getByLabel("Select Route through Rome").check();
    await page.getByLabel("Select Travel budget").check();
    await page.getByLabel("Select What to see in Rome").check();
    await page.getByLabel("Select tickets.pdf").check();
    await page.getByRole("button", { name: "Move to…" }).click();
    await page.getByLabel("Destination folder").selectOption({ label: PATHS.rome! });
    await page.getByRole("button", { name: "Move", exact: true }).click();
    await expect(page.locator(".item-meta").first()).toContainText("Trips/Rome");
    await noOverflow(page);
    await menusFit(page);
    await page.screenshot({ path: info.outputPath("space.png") });

    await page.getByRole("searchbox").fill("");
    await expect(page.getByRole("link", { name: "Not in a folder", exact: true })).toBeVisible();
    await page.getByRole("link", { name: "Open Trips", exact: true }).click();
    await expect(page).toHaveURL(/folder=trips/);
    await page.reload();
    await expect(page.getByRole("heading", { level: 1, name: "Trips" })).toBeVisible();
    await page.getByRole("button", { name: /^Rome with/ }).click();
    await expect(page.getByRole("link", { name: /Travel budget/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /tickets.pdf/ })).toBeVisible();
    await expect(page.getByRole("link", { name: /What to see in Rome/ })).toHaveAttribute("href", "/app/s/personal/engram/travel/rome.md");
    await page.getByRole("link", { name: /^Open Rome with/ }).click();
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Rome with the whole family");
    await noOverflow(page);
    await menusFit(page);
    await page.screenshot({ path: info.outputPath("folder.png") });

    // An address from before there was one list.
    await page.goto(`${harness.appOrigin}/app/files?space=personal&folder=trips`);
    await expect(page).toHaveURL(/\/app\/s\/personal\?folder=trips$/);
  });
}

test("an artifact and a file are dragged to a folder", async ({ page }) => {
  await serve(page);
  await page.goto(`${harness.appOrigin}/app/s/personal`);
  const folder = page.getByRole("link", { name: "Open Trips", exact: true });
  await page.getByRole("button", { name: /^Trips,/ }).click();
  await page.getByRole("button", { name: /^Rome with/ }).click();
  await page.getByRole("link", { name: /Travel budget/ }).dragTo(folder);
  await expect(page.getByRole("region", { name: "Items in Trips", exact: true }).getByRole("link", { name: /Travel budget/ })).toBeVisible();
  // A file's name is a button, which some browsers do not drag by themselves.
  const moved = page.waitForRequest("**/api/items/move");
  await page.getByRole("button", { name: /tickets.pdf/ }).dragTo(page.getByRole("link", { name: /^Not in a folder/ }));
  expect((await moved).postDataJSON()).toEqual({ refs: ["personal/file/attachments/tickets"], folder_id: null });
});

test("a tick box waits for the pointer, the keyboard, or another tick", async ({ page, browserName }) => {
  await serve(page);
  await page.goto(`${harness.appOrigin}/app/s/personal`);
  const [first, second] = [page.getByLabel("Select Route through Rome"), page.getByLabel("Select Travel budget")];
  await expect(first).toHaveCSS("opacity", "0");
  await page.getByRole("link", { name: /Route through Rome/ }).hover();
  await expect(first).toHaveCSS("opacity", "1");
  await page.mouse.move(0, 0);
  await expect(first).toHaveCSS("opacity", "0");
  // The unfiled heading is the last control before the box.
  await page.getByRole("link", { name: "Not in a folder", exact: true }).focus();
  // Safari only stops at tick boxes with Option held, unless its settings say otherwise.
  await page.keyboard.press(browserName === "webkit" ? "Alt+Tab" : "Tab");
  await expect(first).toBeFocused();
  await expect(first).toHaveCSS("opacity", "1");
  await page.keyboard.press("Space");
  await expect(second).toHaveCSS("opacity", "1");
});
