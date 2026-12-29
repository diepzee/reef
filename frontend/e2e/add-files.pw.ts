/** Adding files by choosing, by dropping, and by the link an assistant gives. */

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

const PDF = { name: "policy 2027.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.7") };

/** Serve the spaces and take uploads; gives back the body of each. */
async function serve(page: Page): Promise<string[]> {
  const sent: string[] = [];
  const space = (name: string) => ({
    space: name, writable: true, total_files: 0, unsorted_files: 0, total_artifacts: 0, unsorted_artifacts: 0, folders: [],
  });
  await page.route("**/api/folders", (route) =>
    route.fulfill({ json: { spaces: [space("personal")], max_file_bytes: 1_000_000 } }),
  );
  await page.route("**/api/items?*", (route) =>
    route.fulfill({ json: { total: 0, kind_counts: { engram: 0, artifact: 0, file: 0 }, items: [] } }),
  );
  await page.route("**/api/spaces/personal/files", (route) => {
    expect(route.request().headers()["x-reef-csrf"]).toBe("1");
    sent.push(route.request().postDataBuffer()?.toString("utf8") ?? "");
    return route.fulfill({ json: { key: `attachments/${sent.length}`, text: "not_read" } });
  });
  return sent;
}

for (const width of [1280, 390]) {
  test(`files are chosen, described and sent, ${width} wide`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await serve(page);
    await page.goto(`${harness.appOrigin}/app/s/personal`);
    await page.getByRole("button", { name: "New", exact: true }).click();
    const opening = page.waitForEvent("filechooser");
    await page.getByRole("menuitem", { name: "Files…" }).click();
    await (await opening).setFiles([PDF, { ...PDF, name: `${"a long name ".repeat(12)}.pdf` }]);
    await expect(page.getByRole("heading", { name: "Add to personal" })).toBeFocused();
    await page.getByRole("textbox", { name: /What is it/ }).first().fill("Car insurance");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await page.getByRole("button", { name: "Add 2 files" }).click();
    await expect(page.getByRole("heading", { name: "2 files added to personal" })).toBeVisible();
  });
}

test("a dropped file waits for a yes before it is sent", async ({ page }) => {
  const sent = await serve(page);
  await page.goto(`${harness.appOrigin}/app/s/personal`);
  await expect(page.getByRole("button", { name: "New", exact: true })).toBeVisible();
  const files = await page.evaluateHandle(() => {
    const transfer = new DataTransfer();
    transfer.items.add(new File(["x"], "dropped.txt", { type: "text/plain" }));
    return transfer;
  });
  await page.dispatchEvent("body", "dragenter", { dataTransfer: files });
  await expect(page.getByText("Drop to add to personal")).toBeVisible();
  await page.dispatchEvent("body", "drop", { dataTransfer: files });
  await expect(page.getByText("dropped.txt")).toBeVisible();
  expect(sent).toEqual([]);
  await page.getByRole("button", { name: "Add 1 file" }).click();
  await expect(page.getByRole("heading", { name: "1 file added to personal" })).toBeVisible();
});

test("the link's details survive signing in on the way", async ({ page }) => {
  const sent = await serve(page);
  let signedIn = false;
  await page.route("**/api/me", (route) =>
    signedIn ? route.fallback() : route.fulfill({ status: 401, json: { error: "unauthenticated" } }),
  );
  await page.route("**/api/auth/login?*", (route) => {
    signedIn = true;
    const back = new URL(route.request().url()).searchParams.get("return_to")!;
    expect(route.request().url()).not.toContain("insurance");
    return route.fulfill({ contentType: "text/html", body: `<script>location.replace(${JSON.stringify(back)})</script>` });
  });
  await page.goto(`${harness.appOrigin}/app/add#space=personal&description=Car%20insurance%20%26%20more&tag=car`);
  await expect(page).toHaveURL(`${harness.appOrigin}/app/add`);
  const opening = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Choose file" }).click();
  await (await opening).setFiles(PDF);
  await expect(page.getByRole("textbox", { name: /What is it/ })).toHaveValue("Car insurance & more");
  await page.getByRole("button", { name: "Add 1 file" }).click();
  await expect(page.getByText("Go back to your assistant")).toBeVisible();
  expect(sent).toHaveLength(1);
});
