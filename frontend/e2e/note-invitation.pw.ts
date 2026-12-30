/** Synthetic browser journeys; identity and permissions use separate real DB tests. */
import { expect, test, type Page } from "@playwright/test";
import { ViewerTestHarness } from "./server";
let harness: ViewerTestHarness;
test.beforeAll(async () => { harness = new ViewerTestHarness(); await harness.start(); });
test.afterAll(async () => { await harness.stop(); });
const source = { space: "team", path: "launch.md", title: "Synthetic launch", contributor: "Alice", version: 1, body: "The synthetic Atlas launch is on 8 May." };
const target = "/app/invited/space/note/note?entry=invitation";
async function setup(page: Page) {
  await page.route("**/api/index", route => route.fulfill({ json: { spaces: [{ alias: "personal", engrams: [], artifacts: [] }, { alias: "team", engrams: [], artifacts: [] }] } }));
  await page.route("**/api/connect", route => route.fulfill({ json: { tracked: false, connected: true, started: false, first_client: "claude" } }));
  await page.route("**/api/jumpstart", route => route.fulfill({ status: 404, json: { error: "not_found" } }));
}
for (const width of [1280, 390]) {
  test(`preview, cancellation and explicit note invitation at ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 }); await setup(page);
    await page.route("**/api/engrams/personal/launch.md", route => route.fulfill({ json: { ...source, space: "personal", tags: [], updated_at: "2026-12-30T12:00:00Z", links: [], artifacts: [] } }));
    await page.route("**/api/note-invitations/options", route => route.fulfill({ json: { spaces: ["team"] } }));
    const calls: any[] = [];
    await page.route("**/api/note-invitations", route => {
      const body = route.request().postDataJSON(); calls.push(body);
      return route.fulfill({ json: body.confirm ? { link: harness.appOrigin + target, message: "Alice invited you to Reef. Sign in with bob@example.test.", email: body.email } : { token: "consent", text: source.body, effect: "The original becomes a pointer to team/launch.md.", recipient: body.email, destination: "team", path: "launch.md", members: [{ name: "Alice", email: "alice@example.test" }], access: "The recipient can read and write every note, file and artifact in this space, including future additions.", original_moves: true } });
    });
    await page.goto(harness.appOrigin + "/app/s/personal/engram/launch.md");
    await page.getByRole("button", { name: "Invite a colleague from this note" }).click();
    await page.getByLabel("Recipient email").fill("bob@example.test");
    await page.getByRole("button", { name: "Review sharing" }).click();
    await expect(page.getByText("The original becomes a pointer to team/launch.md.")).toBeVisible();
    await expect(page.getByText(/including future additions/)).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: `/private/tmp/reef-note-invitation-preview-${width}.png`, fullPage: true });
    await page.getByRole("button", { name: "Cancel", exact: true }).click();
    expect(calls).toHaveLength(1); expect(calls[0].confirm).toBeUndefined();
    await page.getByRole("button", { name: "Invite a colleague from this note" }).click();
    await page.getByLabel("Recipient email").fill("bob@example.test");
    await page.getByRole("button", { name: "Review sharing" }).click();
    await page.getByRole("button", { name: "Confirm sharing and invitation" }).click();
    await expect(page.getByText(/Access is ready for bob@example.test/)).toBeVisible();
    expect(calls[2]).toEqual({ ...calls[1], confirm: "consent" });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
  test(`recipient inspects, connects, compares and loses revoked access at ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 }); await setup(page);
    let accepts = 0, revoked = false;
    await page.route("**/api/invited/space/note/note**", route => {
      if (revoked) return route.fulfill({ status: 404, json: { error: "not_found" } });
      const { body, ...metadata } = source;
      if (route.request().method() === "POST") accepts++;
      return route.fulfill({ json: route.request().method() === "POST" || route.request().url().endsWith("/source") ? source : metadata });
    });
    await page.goto(harness.appOrigin + target);
    await expect(page.getByRole("button", { name: "Open shared note" })).toBeVisible();
    expect(accepts).toBe(0); await expect(page.getByText(source.body, { exact: true })).toHaveCount(0);
    await page.getByRole("button", { name: "Open shared note" }).click();
    await expect(page.getByText(source.body, { exact: true })).toBeVisible();
    await expect(page.getByText("Contributed by Alice · team")).toBeVisible(); expect(accepts).toBe(1);
    await page.getByRole("button", { name: "I've already connected Claude", exact: true }).click();
    await expect(page.getByText(/Start a new chat in Claude/)).toBeVisible();
    await page.getByLabel("Choose your assistant").selectOption("ChatGPT");
    await expect(page.getByText(/Start a new chat/)).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Use my connected assistant" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "I've already connected ChatGPT", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Connect an assistant", exact: true }).click();
    await expect(page.getByText(/same Reef account/)).toBeVisible();
    await page.getByRole("button", { name: "Continue to the question" }).click();
    await expect(page.getByText(/Quote the supporting passage and cite this note/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Yes", exact: true })).toHaveCount(0);
    await page.getByRole("button", { name: "I have an answer to compare" }).click();
    await page.getByRole("button", { name: "Yes", exact: true }).click();
    await expect(page.getByText(/Thanks for checking the source/)).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: `/private/tmp/reef-shared-source-answer-${width}.png`, fullPage: true });
    revoked = true; await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(page.getByText("This shared note is unavailable for this account")).toBeVisible();
    await expect(page.getByText(source.body, { exact: true })).toHaveCount(0);
  });
  test(`signed-out source destination survives cancellation and retry at ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 }); await setup(page);
    let signedIn = false, attempts = 0;
    await page.route("**/api/me", route => signedIn ? route.fallback() : route.fulfill({ status: 401, headers: { "x-reef-session-ended": "1" }, json: { error: "unauthenticated" } }));
    await page.route("**/api/invited/space/note/note", route => route.fulfill({ json: source }));
    await page.route("**/api/auth/login?*", route => {
      const back = new URL(route.request().url()).searchParams.get("return_to")!;
      expect(back).toBe(target);
      const next = ++attempts === 1 ? `/app/signed-out?${new URLSearchParams({ return_to: back })}` : back;
      signedIn = attempts > 1;
      return route.fulfill({ contentType: "text/html", body: `<script>location.replace(${JSON.stringify(next)})</script>` });
    });
    await page.goto(harness.appOrigin + target);
    await page.getByRole("link", { name: "Sign in", exact: true }).click();
    await page.getByRole("link", { name: "Sign in", exact: true }).click();
    await expect(page.getByRole("button", { name: "Open shared note" })).toBeVisible();
    expect(attempts).toBe(2); expect(new URL(page.url()).pathname + new URL(page.url()).search).toBe(target);
  });
}
