/** Synthetic combined UI contract; no real provider or recipient is contacted. */
import { expect, test } from "@playwright/test";
import { ViewerTestHarness } from "./server";

let harness: ViewerTestHarness;
test.beforeAll(async () => { harness = new ViewerTestHarness(); await harness.start(); });
test.afterAll(async () => { await harness.stop(); });

for (const width of [1280, 390]) {
  test(`trip copy and feedback never imply sharing consent, ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    const owned = { path: "trip-example-synthetic.md", title: "Synthetic trip", body: "Meet by the west door." };
    let copied = false, copies = 0, options = 0;
    const invitations: Record<string, unknown>[] = [];
    await page.route("**/api/examples/trip", route => route.fulfill({ json: { ...owned, revision: "north-quay-v1", question: "Where do we meet?", copyable: true, copy: copied ? owned : null } }));
    await page.route("**/api/examples/trip/copy", route => {
      expect(route.request().postDataJSON()).toEqual({ revision: "north-quay-v1", confirm: true });
      copied = true; copies++; return route.fulfill({ json: { copy: owned } });
    });
    await page.route("**/api/connect", route => route.fulfill({ json: { tracked: false, connected: true, started: false } }));
    await page.route("**/api/jumpstart", route => route.fulfill({ status: 404, json: { error: "disabled" } }));
    await page.route("**/api/note-invitations/options", route => { options++; return route.fulfill({ json: { spaces: ["team"] } }); });
    await page.route("**/api/note-invitations", route => {
      invitations.push(route.request().postDataJSON());
      return route.fulfill({ json: { token: "synthetic-consent", text: owned.body, recipient: "synthetic@example.test", destination: "team", path: owned.path, effect: "The original moves to the shared space.", access: "All members can read it.", members: [] } });
    });
    await page.goto(`${harness.appOrigin}/app/example-trip?entry=example-trip`);
    await expect(page.getByRole("button", { name: "Create private copy in Personal" })).toBeVisible();
    expect(copies).toBe(0); expect(options).toBe(0); expect(invitations).toEqual([]);
    await page.getByRole("button", { name: "Create private copy in Personal" }).click();
    await page.getByRole("button", { name: "Check with an assistant (optional)" }).click();
    await expect(page.getByRole("button", { name: "Yes", exact: true })).toBeVisible();
    expect(copies).toBe(1); expect(options).toBe(0); expect(invitations).toEqual([]);
    await page.getByRole("button", { name: "Yes", exact: true }).click();
    await expect(page.getByRole("button", { name: "Invite a colleague from this note" })).toBeVisible();
    expect(options).toBe(0); expect(invitations).toEqual([]);
    await page.getByRole("button", { name: "Invite a colleague from this note" }).click();
    await expect(page.getByLabel("Destination shared space")).toHaveValue("team");
    await expect(page.getByText(`Source: personal/${owned.path}`)).toBeVisible();
    await page.getByLabel("Recipient email").fill("synthetic@example.test");
    await page.getByRole("button", { name: "Review sharing" }).click();
    await expect(page.getByRole("button", { name: "Confirm sharing and invitation" })).toBeVisible();
    expect(invitations).toEqual([{ space: "personal", path: owned.path, destination: "team", email: "synthetic@example.test" }]);
    await page.getByRole("button", { name: "Cancel", exact: true }).click();
    await expect(page.getByRole("button", { name: "Confirm sharing and invitation" })).toHaveCount(0);
    expect(invitations).toHaveLength(1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
}
