/** Actual loopback Reef UI/API; the seeded session substitutes external sign-in. */
import { chromium, expect } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";

const origin = process.env.REEF_TRIP_ORIGIN!;
const width = Number(process.env.REEF_TRIP_WIDTH);
const out = process.env.REEF_TRIP_CAPTURE_DIR!;
await mkdir(out, { recursive: true });
const browser = await chromium.launch();
try {
  const context = await browser.newContext({ viewport: { width, height: 900 }, reducedMotion: "reduce" });
  const page = await context.newPage();
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto(origin + "/examples/trip");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("A quiet afternoon at North Quay");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("main")).toBeFocused();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: join(out, `trip-${width}-public.png`), fullPage: true });
  await expect(page.getByRole("link", { name: "Use this as a starting point" })).toHaveAttribute("href", "/app/example-trip?entry=example-trip");
  // Backend tests exercise real join/callback with an OIDC substitute. Here only
  // a seeded local account is used; no provider page or authorization is claimed.
  await context.addCookies([{ name: "reef_session", value: process.env.REEF_TRIP_COOKIE!, domain: "127.0.0.1", path: "/", httpOnly: true, sameSite: "Lax" }]);
  await page.getByRole("link", { name: "Use this as a starting point" }).click();
  await expect(page.getByRole("heading", { name: "Preview your private copy" })).toBeVisible();
  const peek = () => page.evaluate(async () => (await fetch("/api/examples/trip")).json());
  expect((await peek()).copy).toBeNull();
  await page.getByRole("link", { name: "Cancel — return to the example" }).click();
  expect((await peek()).copy).toBeNull();
  await page.getByRole("link", { name: "Use this as a starting point" }).click();
  await expect(page.getByRole("button", { name: "Create private copy in Personal" })).toBeVisible();
  await page.screenshot({ path: join(out, `trip-${width}-preview.png`), fullPage: true });
  await page.getByRole("button", { name: "Create private copy in Personal" }).click();
  await expect(page.getByRole("heading", { name: "Your private trip copy" })).toBeVisible();
  const saved = (await peek()).copy;
  expect(saved.body).toContain("west door");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Your private trip copy" })).toBeVisible();
  expect((await peek()).copy.path).toBe(saved.path);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: join(out, `trip-${width}-owned.png`), fullPage: true });
  await page.getByRole("link", { name: "Open or edit your copy" }).click();
  await expect(page.getByRole("heading", { level: 1, name: saved.title })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Your private trip copy" })).toBeVisible();
  await page.getByRole("button", { name: "Check with an assistant (optional)" }).click();
  await expect(page.getByRole("heading", { name: "Connect your assistant", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Continue", exact: true }).filter({ visible: true }).click();
  await expect(page.getByRole("heading", { name: "Check your first answer", exact: true })).toBeVisible();
  await expect(page.getByText(/In the synthetic North Quay trip, where do we meet/)).toBeVisible();
  await page.screenshot({ path: join(out, `trip-${width}-question.png`), fullPage: true });
  expect(errors).toEqual([]);
  await writeFile(join(out, `trip-${width}.json`), JSON.stringify({ width, public: "fixed synthetic content", authentication: "seeded local session; no provider", cancelCreatesNothing: true, sameCopyAfterReload: true, privateSourceContainsExpectedFact: true, optionalConnectHasSourceQuestion: true, providerAnswer: "not tested or confirmed", device: "responsive Chromium, not a physical phone", pageErrors: errors }, null, 2));
  await context.close();
} finally { await browser.close(); }
