/** Frontend integration with synthetic APIs; real OIDC/admission is tested separately. */
import { expect, test, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { ViewerTestHarness } from "./server";

let harness: ViewerTestHarness;
test.beforeAll(async () => { harness = new ViewerTestHarness(); await harness.start(); });
test.afterAll(async () => { await harness.stop(); });

async function setup(page: Page) {
  await page.route("**/api/index", route => route.fulfill({ json: { spaces: [{ alias: "personal", name: "Personal", engrams: [], artifacts: [] }] } }));
  await page.route("**/api/connect", route => route.fulfill({ json: { tracked: false, connected: false, started: false } }));
  await page.route("**/api/jumpstart", route => route.fulfill({ status: 404, json: { error: "not_found" } }));
  await page.route("**/api/folders", route => route.fulfill({ json: { spaces: [{ space: "personal", writable: true, folders: [] }], max_file_bytes: 1_000_000 } }));
  await page.route("**/api/items?*", route => route.fulfill({ json: { total: 0, items: [], kind_counts: { file: 0, artifact: 0, engram: 0 } } }));
}

for (const width of [1280, 390]) {
  test(`an existing account can connect the assistant named by its entry, ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await setup(page);
    await page.route("**/api/connect", route => route.fulfill({ json: { tracked: true, connected: true, started: true, confirmed: true } }));
    await page.route("**/api/index", route => route.fulfill({ json: { spaces: [{ alias: "personal", engrams: [{ path: "first-fact-00000000-0000-0000-0000-000000000001.md", title: "When is the synthetic trip?", updated: "2026-12-30T12:00:00Z" }], artifacts: [] }] } }));
    await page.goto(`${harness.appOrigin}/app?entry=directory-chatgpt`);
    await expect(page.getByLabel("Choose your assistant")).toBeVisible();
    await expect(page.getByLabel("Choose your assistant")).toHaveValue("ChatGPT");
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await expect(page.getByText(/Use Reef recall in my personal space to answer/)).toContainText("When is the synthetic trip?");
  });

  test(`assistant entry reaches a source-checked answer, ${width}`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    await setup(page);
    let saved: Record<string, unknown> | undefined;
    await page.route("**/api/engrams/personal/first-fact-*", route => {
      saved = route.request().postDataJSON();
      return route.fulfill({ json: { ...saved, path: new URL(route.request().url()).pathname.split("/").at(-1), space: "personal", version: 1 } });
    });
    await page.goto(`${harness.appOrigin}/app?entry=guide-chatgpt`);
    await expect(page).toHaveURL(/\/app\/connect\?entry=guide-chatgpt$/);
    await page.getByLabel("One fact to remember").fill("Our synthetic trip starts on 8 May.");
    await page.getByLabel("Question to ask later").fill("When does our synthetic trip start?");
    await page.getByRole("button", { name: "Save fact", exact: true }).click();
    await expect(page.getByLabel("Choose your assistant")).toHaveValue("ChatGPT");
    expect(saved).toMatchObject({ body: "Our synthetic trip starts on 8 May.", expected_version: 0 });
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await expect(page.getByText(/Use Reef recall in my personal space to answer/)).toContainText("When does our synthetic trip start?");
    await page.getByText("Compare with the source", { exact: true }).click();
    await expect(page.getByRole("blockquote")).toContainText("8 May");
    await expect(page.getByRole("link", { name: /Open original/ })).toHaveAttribute("href", /\/app\/s\/personal\/engram\/first-fact-/);
    await page.getByRole("button", { name: "No", exact: true }).click();
    await page.getByRole("button", { name: "Try again", exact: true }).click();
    await page.getByRole("button", { name: "Yes", exact: true }).click();
    await expect(page.getByRole("button", { name: "Connect another assistant" })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: testInfo.outputPath(`reef-entry-answer-${width}.png`) });
  });

  for (const destination of ["/app/connect?entry=directory-claude", "/app/add?entry=guide-pdf"]) {
    test(`signed-out entry survives a cancelled sign-in and retry, ${destination}, ${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await setup(page);
      let signedIn = false;
      let attempts = 0;
      await page.route("**/api/me", route => signedIn ? route.fallback() : route.fulfill({ status: 401, headers: { "x-reef-session-ended": "1" }, json: { error: "unauthenticated" } }));
      await page.route("**/api/auth/login?*", route => {
        const back = new URL(route.request().url()).searchParams.get("return_to")!;
        expect(back).toBe(destination);
        const next = ++attempts === 1 ? `/app/signed-out?${new URLSearchParams({ return_to: back })}` : back;
        signedIn = attempts > 1;
        return route.fulfill({ contentType: "text/html", body: `<script>location.replace(${JSON.stringify(next)})</script>` });
      });
      await page.goto(`${harness.appOrigin}${destination}`);
      await page.getByRole("link", { name: "Sign in", exact: true }).click();
      await page.getByRole("link", { name: "Sign in", exact: true }).click();
      await expect(page).toHaveURL(`${harness.appOrigin}${destination}`);
      if (destination.includes("guide-pdf")) await expect(page.getByRole("button", { name: "Choose files", exact: true })).toBeVisible();
      else await expect(page.getByLabel("One fact to remember")).toBeVisible();
      expect(attempts).toBe(2);
    });
  }

  test(`file entry keeps the goal through cancel, upload, reading and refresh, ${width}`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    await setup(page);
    let uploaded = false;
    let readable = false;
    await page.route("**/api/spaces/personal/files", route => { uploaded = true; return route.fulfill({ json: { key: "synthetic-trip", text: "waiting" } }); });
    await page.route("**/api/items?*", route => route.fulfill({ json: { total: uploaded ? 1 : 0, kind_counts: { file: uploaded ? 1 : 0, artifact: 0, engram: 0 }, items: uploaded ? [{ kind: "file", file: { space: "personal", key: "synthetic-trip", filename: "Synthetic trip.txt", text_status: readable ? "read" : "waiting" } }] : [] } }));
    await page.goto(`${harness.appOrigin}/app?entry=guide-pdf`);
    await expect(page).toHaveURL(/\/app\/add\?entry=guide-pdf$/);
    const file = { name: "Synthetic trip.txt", mimeType: "text/plain", buffer: Buffer.from("Our synthetic trip starts on 8 May.") };
    const chooseFile = async () => {
      const chooser = page.waitForEvent("filechooser");
      await page.getByRole("button", { name: "Choose files", exact: true }).click();
      await (await chooser).setFiles(file);
    };
    await chooseFile();
    await page.getByRole("button", { name: "Cancel", exact: true }).click();
    expect(uploaded).toBe(false);
    await chooseFile();
    await page.getByRole("button", { name: "Add 1 file" }).click();
    await page.getByRole("link", { name: "Ask about your file" }).click();
    await expect(page.getByText(/No readable file in Personal yet/)).toBeVisible();
    readable = true;
    await page.getByRole("button", { name: "Check files again" }).click();
    await expect(page.getByRole("link", { name: "Synthetic trip.txt", exact: true })).toBeVisible();
    await page.reload();
    await expect(page.getByRole("link", { name: "Synthetic trip.txt", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await expect(page.getByText(/Use Reef recall in my personal space to find the file/)).toContainText("Synthetic trip.txt");
    expect(page.url()).not.toContain("Synthetic");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: testInfo.outputPath(`reef-entry-file-${width}.png`) });
  });

  test(`website offers real entry actions without unrestricted access promises, ${width}`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    const html = (await readFile(new URL("../../site/index.html", import.meta.url), "utf8")).replace("__DOOR__", "<p>New accounts currently need an invitation.</p>");
    await page.route("**/site/*", async route => {
      const name = new URL(route.request().url()).pathname.split("/").at(-1)!;
      if (!/^(geist(?:-mono)?-latin(?:-ext)?\.woff2|folio\.js|app-(light|dark)\.png)$/.test(name)) return route.fallback();
      await route.fulfill({ body: await readFile(new URL(`../../site/${name}`, import.meta.url)),
        contentType: name.endsWith(".js") ? "text/javascript" : name.endsWith(".png") ? "image/png" : "font/woff2" });
    });
    await page.route("**/entry-site", route => route.fulfill({ contentType: "text/html", body: html }));
    await page.goto(`${harness.appOrigin}/entry-site`);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Preserve what you grow.");
    await expect(page.getByRole("link", { name: "Get started free" }).first()).toHaveAttribute("href", "/app/connect?entry=home");
    await expect(page.getByRole("link", { name: "Get started free" })).toHaveCount(2);
    await expect(page.getByRole("link", { name: "See how it works", exact: true })).toHaveCount(1);
    await expect(page.getByRole("link", { name: "See how it works", exact: true })).toHaveAttribute("href", "#examples");
    await expect(page.locator(".hero-actions").getByRole("link", { name: "Ask about a file" })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Sign in", exact: true })).toHaveAttribute("href", "/api/auth/login");
    await page.evaluate(() => document.fonts.ready);
    for (const theme of ["light", "dark"] as const) {
      await page.evaluate(t => document.documentElement.setAttribute("data-theme", t), theme);
      await expect(page.locator(".hero-actions .btn").first()).toHaveCSS("background-color", theme === "dark" ? "rgb(255, 255, 255)" : "rgb(23, 23, 23)");
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await page.screenshot({ path: testInfo.outputPath(`hero-${width}-${theme}.png`) });
    }
    await page.getByRole("link", { name: "See how it works", exact: true }).click();
    await expect(page).toHaveURL(/#examples$/);
    await setup(page);
    await page.route("**/api/me", route => route.fulfill({ status: 401, headers: { "x-reef-session-ended": "1" }, json: { error: "unauthenticated" } }));
    await page.getByRole("link", { name: "Get started free", exact: true }).first().click();
    const signIn = page.getByRole("link", { name: "Sign in", exact: true });
    await expect(signIn).toBeVisible();
    expect(new URL((await signIn.getAttribute("href"))!, harness.appOrigin).searchParams.get("return_to")).toBe("/app/connect?entry=home");
    await page.screenshot({ path: testInfo.outputPath(`signed-out-${width}.png`) });
    await page.unroute("**/api/me");
    await page.goto(`${harness.appOrigin}/app/connect?entry=home`);
    await expect(page.getByLabel("One fact to remember")).toBeVisible();
    const fileChoice = page.getByRole("link", { name: "Ask about a file", exact: true });
    await expect(fileChoice).toHaveCount(1);
    await expect(fileChoice).toHaveAttribute("href", "/app/add?entry=guide-pdf");
    await page.screenshot({ path: testInfo.outputPath(`setup-choice-${width}.png`) });
    await fileChoice.click();
    await expect(page).toHaveURL(/\/app\/add\?entry=guide-pdf$/);
    await expect(page.getByRole("button", { name: "Choose files" })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: testInfo.outputPath(`reef-entry-site-${width}.png`) });
  });
}

test("unknown, repeated and retired hints fall back without reviving stored intent", async ({ page }) => {
  await setup(page);
  await page.addInitScript(() => sessionStorage.setItem("reef.entry", JSON.stringify({ entry: "guide-pdf", expires: 1 })));
  for (const search of ["?entry=retired-example", "?entry=home&entry=guide-pdf"]) {
    await page.goto(`${harness.appOrigin}/app/connect${search}`);
    await expect(page.getByText(/This starting point is no longer available/)).toBeVisible();
    await expect(page.getByLabel("One fact to remember")).toBeVisible();
  }
  await page.goto(`${harness.appOrigin}/app/connect`);
  await expect(page.getByLabel("One fact to remember")).toBeVisible();
  await expect(page.getByText(/This starting point is no longer available/)).toHaveCount(0);
});
