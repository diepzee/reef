/** Browser interactions use explicitly synthetic sessions. Server authority is tested with Postgres. */
import { expect, test, type Page } from "@playwright/test";
import { ViewerTestHarness } from "./server";
let harness: ViewerTestHarness;
test.beforeAll(async () => { harness = new ViewerTestHarness(); await harness.start(); });
test.afterAll(async () => { await harness.stop(); });
async function serve(page: Page) {
  let remembered = false;
  let removed = false;
  const control = { failLoad: false, failSave: false, sent: [] as string[] };
  await page.route("**/api/me/devices**", async (route) => {
    const request = route.request(), path = new URL(request.url()).pathname;
    if (request.method() !== "GET") {
      expect(request.headers()["x-reef-csrf"]).toBe("1");
      control.sent.push(`${request.method()} ${path}`);
      if (control.failSave) return route.fulfill({ status: 503, json: { error: "unavailable" } });
    } else if (control.failLoad) return route.fulfill({ status: 503, json: { error: "unavailable" } });
    if (request.method() === "PATCH") remembered = request.postDataJSON().remembered;
    if (request.method() === "DELETE") {
      removed = true;
      return route.fulfill({ json: { signed_out: path !== "/api/me/devices/laptop" } });
    }
    return route.fulfill({ json: { devices: [
      { id: "phone", label: "Safari on iPhone", current: true, remembered, created_at: "2026-12-26T14:00:00Z", last_seen_at: "2026-12-29T14:00:00Z", expires_at: "2027-01-02T14:00:00Z" },
      ...removed ? [] : [{ id: "laptop", label: "Firefox on Mac", current: false, remembered: true, created_at: "2026-12-20T11:00:00Z", last_seen_at: "2026-12-28T15:00:00Z", expires_at: "2027-03-28T15:00:00Z" }],
    ] } });
  });
  return control;
}
for (const width of [390, 1280]) {
  test(`remember, reload, cancel and revoke, ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    const control = await serve(page);
    await page.goto(`${harness.appOrigin}/app/settings`);
    const toggle = page.getByRole("switch", { name: "Remember this device" });
    await expect(toggle).not.toBeChecked();
    await toggle.click();
    await expect(toggle).toBeChecked();
    await expect(page.getByRole("status")).toHaveText("This device is now remembered.");
    await page.reload();
    await expect(toggle).toBeChecked();
    await toggle.click();
    await expect(page.getByRole("button", { name: "Cancel", exact: true })).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(toggle).toBeFocused();
    await expect(toggle).toBeChecked();
    const remote = page.getByRole("button", { name: "Sign out Firefox on Mac", exact: true });
    await remote.click();
    await expect(page.getByRole("heading", { name: "Sign out Firefox on Mac?" })).toBeVisible();
    await page.getByRole("button", { name: "Cancel", exact: true }).click();
    expect(control.sent).toEqual(["PATCH /api/me/devices/current"]);
    await remote.click();
    await page.getByRole("button", { name: "Confirm sign out" }).click();
    await expect(remote).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "Device access" })).toBeFocused();
    await expect(toggle).toBeChecked();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await page.getByRole("button", { name: "Sign out everywhere", exact: true }).click();
    await page.getByRole("button", { name: "Confirm sign out" }).click();
    await expect(page).toHaveURL(`${harness.appOrigin}/app/signed-out`);
  });
}
test("load and mutation failures retain state and allow retry", async ({ page }) => {
  const control = await serve(page);
  control.failLoad = true;
  await page.goto(`${harness.appOrigin}/app/settings`);
  await expect(page.getByRole("alert")).toContainText("could not be loaded");
  control.failLoad = false;
  await page.getByRole("button", { name: "Try again" }).click();
  const toggle = page.getByRole("switch", { name: "Remember this device" });
  control.failSave = true;
  await toggle.click();
  await expect(page.getByRole("alert")).toContainText("could not be saved");
  await expect(toggle).not.toBeChecked();
  control.failSave = false;
  await toggle.click();
  await expect(toggle).toBeChecked();
  control.failSave = true;
  await page.getByRole("button", { name: "Sign out Firefox on Mac", exact: true }).click();
  await page.getByRole("button", { name: "Confirm sign out" }).click();
  await expect(page.getByRole("alert")).toContainText("may still be signed in");
  await expect(page.getByRole("button", { name: "Cancel", exact: true })).toBeEnabled();
  control.failSave = false;
  await page.getByRole("button", { name: "Confirm sign out" }).click();
  await expect(page.getByRole("status")).toHaveText("Firefox on Mac was signed out of Reef.");
});
test("current browser sign-out and stop remembering", async ({ page }) => {
  await serve(page);
  await page.goto(`${harness.appOrigin}/app/settings`);
  const toggle = page.getByRole("switch", { name: "Remember this device" });
  await toggle.click();
  await expect(toggle).toBeChecked();
  await toggle.click();
  await page.getByRole("button", { name: "Stop remembering", exact: true }).click();
  await expect(toggle).not.toBeChecked();
  await page.getByRole("button", { name: "Sign out Safari on iPhone (this device)", exact: true }).click();
  await page.getByRole("button", { name: "Confirm sign out" }).click();
  await expect(page).toHaveURL(`${harness.appOrigin}/app/signed-out`);
});

test("Settings is reachable from the account menu", async ({ page }) => {
  await serve(page);
  await page.goto(`${harness.appOrigin}/app`);
  await page.getByRole("button", { name: "Test Reader", exact: true }).click();
  await page.getByRole("menuitem", { name: "Settings", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Device access" })).toBeVisible();
});

test("an ended session waits for an explicit sign-in instead of auto-login", async ({ page }) => {
  let loginRequests = 0;
  await page.route("**/api/auth/login*", (route) => { loginRequests++; return route.fulfill({ status: 200, body: "Sign in" }); });
  for (const endpoint of ["me", "index", "me/devices"]) {
    await page.route(`**/api/${endpoint}`, (route) => route.fulfill({ status: 401, headers: { "x-reef-session-ended": "1" }, json: { error: "unauthenticated" } }));
  }
  await page.goto(`${harness.appOrigin}/app/settings`);
  await expect(page.getByRole("heading", { name: "Signed out", exact: true })).toBeVisible();
  expect(loginRequests).toBe(0);
  const link = page.getByRole("link", { name: "Sign in", exact: true });
  await expect(link).toHaveAttribute("href", "/api/auth/login?reauth=1&return_to=%2Fapp%2Fsettings");
  await link.click();
  expect(loginRequests).toBe(1);
});
