/** Public publishing routes, keyboard navigation and a synthetic activation boundary. */
import { createServer, type Server } from "node:http";
import { readFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import { tmpdir } from "node:os";
import { expect, test } from "@playwright/test";

let server: Server;
let origin: string;
test.beforeAll(async () => {
  const root = resolve(import.meta.dirname, "../..");
  const routes: Record<string, string> = JSON.parse(await readFile(resolve(root, "site/publications/routes.json"), "utf8"));
  // Serve the committed HTML/assets, like the existing viewer harness. The real
  // Python handlers and canonical/404 rules are exercised by the ASGI tests.
  server = createServer(async (req, res) => {
    const path = new URL(req.url!, "http://test").pathname;
    const filename = routes[path] ?? ({ "/": "index.html", "/docs": "docs.html", "/guides/samples/lantern-practice.pdf": "publications/samples/lantern-practice.pdf" } as Record<string, string>)[path]
      ?? (/^\/site\/[a-z0-9.-]+$/.test(path) ? path.slice(6) : undefined);
    try {
      const file = path === "/favicon.svg" ? resolve(root, "frontend/public/reef.svg") : filename ? resolve(root, "site", filename) : "";
      const bytes = await readFile(file);
      const type = file.endsWith(".pdf") ? "application/pdf" : file.endsWith(".css") ? "text/css" : file.endsWith(".js") ? "text/javascript" : file.endsWith(".svg") ? "image/svg+xml" : file.endsWith(".woff2") ? "font/woff2" : "text/html";
      res.writeHead(200, { "content-type": type, ...(type === "application/pdf" ? { "content-disposition": 'attachment; filename="reef-lantern-practice.pdf"' } : {}) });
      res.end(type === "text/html" ? bytes.toString().replace("__DOOR__", "<p>Synthetic preview: access may require an invitation.</p>") : bytes);
    } catch { res.writeHead(404); res.end("Not found"); }
  });
  await new Promise<void>(resolveReady => server.listen(0, "127.0.0.1", resolveReady));
  const address = server.address();
  if (!address || typeof address === "string") throw new Error("Preview did not bind");
  origin = `http://127.0.0.1:${address.port}`;
});
test.afterAll(async () => {
  await new Promise<void>((resolveClosed, reject) => server.close(error => error ? reject(error) : resolveClosed()));
});

for (const width of [1280, 390]) {
  test(`public guides support search, keyboard and safe handoff at ${width}`, async ({ page, browserName }) => {
    await page.setViewportSize({ width, height: 900 });
    const errors: string[] = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(`${origin}/guides`);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Reef guides");
    // WebKit's default traversal uses Option+Tab to include links.
    await page.keyboard.press(browserName === "webkit" ? "Alt+Tab" : "Tab");
    await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.locator("main")).toBeFocused();
    const search = page.getByRole("searchbox", { name: "Find a guide or comparison" });
    await search.fill("not-a-real-workflow");
    await expect(page.getByText(/No matching page/)).toBeVisible();
    await expect(page.getByRole("status")).toHaveText("0 pages");
    await search.fill("source");
    await expect(page.getByRole("link", { name: "Check an AI answer against the note you saved" })).toBeVisible();
    expect(new URL(page.url()).search).toBe("");
    await search.fill("");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: join(tmpdir(), `reef-guides-${width}.png`), fullPage: true });
    await page.getByRole("link", { name: "Check an AI answer against the note you saved" }).click();
    await expect(page).toHaveURL(`${origin}/guides/check-an-answer`);
    await expect(page.getByText(/Last verified/)).toContainText("2026-12-30");
    await expect(page.getByText(/live assistant answer and new-account admission were not tested/)).toBeVisible();
    if (width === 390) await page.getByText("On this page", { exact: true }).click();
    await page.getByRole("link", { name: "Client and plan limits", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Client and plan limits" })).toBeInViewport();
    await page.evaluate(() => scrollTo(0, 0));
    await page.screenshot({ path: join(tmpdir(), `reef-guide-article-${width}.png`), fullPage: true });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    let returnPath = "";
    await page.route("**/app/connect?entry=home", route => {
      returnPath = new URL(route.request().url()).pathname + new URL(route.request().url()).search;
      return route.fulfill({ contentType: "text/html", body: "<h1>Synthetic sign-in boundary</h1>" });
    });
    await page.getByRole("link", { name: "Check your first answer", exact: true }).click();
    await expect(page.getByRole("heading")).toHaveText("Synthetic sign-in boundary");
    expect(returnPath).toBe("/app/connect?entry=home");
    expect(errors).toEqual([]);
  });

  test(`comparison content stays readable in dark mode at ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
    await page.goto(`${origin}/comparisons/evaluate-memory-tools`);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("How to compare memory tools using your own task");
    await expect(page.getByRole("table")).toBeVisible();
    await expect(page.getByRole("link", { name: "Try the check in Reef" })).toHaveAttribute("href", "/app/connect?entry=compare-alternative");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: join(tmpdir(), `reef-comparison-${width}.png`), fullPage: true });
    for (const image of await page.getByRole("img").all()) expect(await image.getAttribute("alt")).toBeTruthy();
  });
}

test("the public reading path works without JavaScript", async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false, viewport: { width: 390, height: 844 } });
  const page = await context.newPage();
  await page.goto(`${origin}/guides`);
  await expect(page.getByRole("searchbox")).toHaveCount(0);
  await page.getByRole("link", { name: "How to compare memory tools using your own task" }).click();
  await expect(page.getByRole("heading", { name: "Use the same small test" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Client and plan limits", exact: true })).toBeVisible();
  await context.close();
});

test("home and docs expose crawlable guide navigation", async ({ page }) => {
  for (const path of ["/", "/docs"]) {
    await page.goto(origin + path);
    await expect(page.getByRole("link", { name: "Guides", exact: true }).first()).toHaveAttribute("href", "/guides");
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
});

for (const width of [1280, 390]) {
  for (const theme of ["light", "dark"] as const) {
    test(`PDF guide preserves readable evidence and action at ${width} ${theme}`, async ({ page, browserName }, testInfo) => {
      await page.setViewportSize({ width, height: 900 });
      await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
      await page.goto(`${origin}/guides`);
      await page.getByRole("searchbox").fill("PDF");
      await page.getByRole("link", { name: "Upload a PDF once and ask your assistant about it later" }).click();
      await expect(page).toHaveURL(`${origin}/guides/pdf-later-answer`);
      await expect(page.getByRole("heading", { level: 1 })).toHaveText("Upload a PDF once and ask your assistant about it later");
      await expect(page.locator('link[rel="canonical"]')).toHaveAttribute("href", "https://reefwith.me/guides/pdf-later-answer");
      await page.evaluate(() => document.fonts.ready);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await page.screenshot({ path: testInfo.outputPath(`pdf-${width}-${theme}.png`) });
      await page.keyboard.press(browserName === "webkit" ? "Alt+Tab" : "Tab");
      await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
      await page.keyboard.press("Enter");
      await expect(page.locator("main")).toBeFocused();
      if (width === 390) await page.getByText("On this page", { exact: true }).click();
      await page.getByRole("link", { name: "When a file or answer needs attention", exact: true }).click();
      await expect(page.getByRole("heading", { name: "When a file or answer needs attention" })).toBeInViewport();
      await page.screenshot({ path: testInfo.outputPath(`pdf-recovery-${width}-${theme}.png`) });
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await expect(page.getByRole("link", { name: "Add a PDF to Reef", exact: true })).toHaveAttribute("href", "/app/add?entry=guide-pdf");
      await expect(page.getByRole("link", { name: "Add a PDF to Reef", exact: true })).toHaveCount(1);
      const sample = page.getByRole("link", { name: "Download the Lantern practice manual (PDF, 3 KB)", exact: true });
      await expect(sample).toHaveAttribute("href", "/guides/samples/lantern-practice.pdf");
      const download = page.waitForEvent("download");
      await sample.click();
      expect((await download).suggestedFilename()).toBe("reef-lantern-practice.pdf");
    });
  }
}

for (const width of [1280, 390]) {
  for (const theme of ["light", "dark"] as const) {
    test(`launch article supports reading and guided entry at ${width} ${theme}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.emulateMedia({ colorScheme: theme });
      await page.goto(`${origin}/guides`);
      await page.getByRole("link", { name: "Introducing Reef: keep what you learn beyond the chat" }).click();
      await expect(page.getByRole("heading", { level: 1 })).toHaveText("Introducing Reef: keep what you learn beyond the chat");
      await expect(page.locator('link[rel="canonical"]')).toHaveAttribute("href", "https://reefwith.me/guides/introducing-reef");
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await expect(page.getByRole("link", { name: "PDF practice guide", exact: true })).toHaveAttribute("href", "/guides/pdf-later-answer");
      const action = page.getByRole("link", { name: "Get started free", exact: true });
      await expect(action).toHaveAttribute("href", "/app/connect?entry=home");
      await page.screenshot({ path: join(tmpdir(), `reef-launch-${width}-${theme}.png`), fullPage: true });
      await action.focus();
      await expect(action).toBeFocused();
      await page.route("**/app/connect?entry=home", route => route.fulfill({ contentType: "text/html", body: "<h1>Synthetic sign-in boundary</h1>" }));
      await page.keyboard.press("Enter");
      await expect(page).toHaveURL(`${origin}/app/connect?entry=home`);
      await expect(page.getByRole("heading")).toHaveText("Synthetic sign-in boundary");
    });
  }
}
