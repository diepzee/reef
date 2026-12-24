/**
 * Cross-engine browser verification for artifact sharing (RUG-210, stage 2).
 *
 * Covers S2.1 (all five kinds without an account), strict token hygiene on
 * `/a#<token>`, uniform refusal text, `view_origin: null` fallback, the app's
 * Share form and list, "Shared with you", and the 409 conflict flow in
 * Chromium, Firefox and WebKit.
 */

import { expect, test, type FrameLocator, type Page } from "@playwright/test";

import { ViewerTestHarness, type TestArtifact, type TestShareLink } from "./server";

let harness: ViewerTestHarness;

test.beforeAll(async () => {
  harness = new ViewerTestHarness();
  await harness.start();
});

test.afterAll(async () => {
  await harness.stop();
});

test.beforeEach(() => {
  harness.resetLogs();
  harness.resetShares();
  harness.viewOriginEnabled = true;
  harness.keepPlaceholderRaw = false;
  harness.artifacts.clear();
});

function innerArtifactFrame(page: Page): FrameLocator {
  return page.frameLocator("iframe.artifact-frame").frameLocator("iframe");
}

function addLink(link: TestShareLink): void {
  harness.shareLinks.set(link.token, link);
}

// ---------------------------------------------------------------------------
// S2.1: Public link opens without an account and shows every kind
// ---------------------------------------------------------------------------

test.describe("S2.1 — public link shows every kind without an account", () => {
  const HTML_SOURCE = `<!doctype html><html><body style="margin:0;padding:16px">
    <h2 id="greeting">Waiting</h2>
    <script>document.getElementById("greeting").textContent = "Public HTML ran";</script>
  </body></html>`;

  const REACT_SOURCE = `
import React, { useState } from "react";
import { Check } from "lucide-react";
import { BarChart, Bar, XAxis, YAxis } from "recharts";

const DATA = [{ name: "Q1", v: 120 }, { name: "Q2", v: 240 }];

export default function SharedCard() {
  const [n, setN] = useState(0);
  return (
    <div id="card" className="p-6 bg-white dark:bg-zinc-900 rounded-lg">
      <div className="flex items-center gap-2"><Check className="w-4 h-4" /><span>Shared React</span></div>
      <button id="btn" type="button" onClick={() => setN((x) => x + 1)}>Count: {n}</button>
      <BarChart width={260} height={140} data={DATA}>
        <XAxis dataKey="name" /><YAxis /><Bar dataKey="v" fill="#c4452b" isAnimationActive={false} />
      </BarChart>
    </div>
  );
}`;

  const MERMAID_SOURCE = `graph TD\n  A[Draft] --> B[Shared]`;
  const SVG_SOURCE = `<svg viewBox="0 0 100 50"><rect width="100" height="50" fill="#c4452b"/><text x="10" y="30" fill="#fff">SVG</text></svg>`;

  const MODES: Array<{ label: string; colorScheme: "light" | "dark"; viewport: { width: number; height: number } }> = [
    { label: "light desktop", colorScheme: "light", viewport: { width: 1280, height: 800 } },
    { label: "dark phone", colorScheme: "dark", viewport: { width: 390, height: 844 } },
  ];

  for (const mode of MODES) {
    test(`all five kinds render on /a without signing in (${mode.label})`, async ({ browser }) => {
      const context = await browser.newContext({
        colorScheme: mode.colorScheme,
        viewport: mode.viewport,
      });
      const page = await context.newPage();
      const pageErrors: string[] = [];
      page.on("pageerror", (err) => pageErrors.push(err.message));

      const markdownSource = `# Shared doc\n\n![remote](${harness.sinkOrigin}/leak.png)\n\nPlain paragraph.`;
      addLink({ token: "tok_html", title: "Public HTML", description: "HTML desc", kind: "html", source: HTML_SOURCE, version: 1, created_at: "2026-12-24T10:00:00Z" });
      addLink({ token: "tok_react", title: "Public React", description: "React desc", kind: "react", source: REACT_SOURCE, version: 1, created_at: "2026-12-24T10:00:00Z" });
      addLink({ token: "tok_mermaid", title: "Public Diagram", description: "Mermaid desc", kind: "mermaid", source: MERMAID_SOURCE, version: 1, created_at: "2026-12-24T10:00:00Z" });
      addLink({ token: "tok_svg", title: "Public SVG", description: "SVG desc", kind: "svg", source: SVG_SOURCE, version: 1, created_at: "2026-12-24T10:00:00Z" });
      addLink({ token: "tok_md", title: "Public Doc", description: "MD desc", kind: "markdown", source: markdownSource, version: 1, created_at: "2026-12-24T10:00:00Z" });

      // 1. HTML
      await page.goto(`${harness.appOrigin}/a#tok_html`);
      await expect(page.getByRole("heading", { level: 1 })).toHaveText("Public HTML");
      await expect(page.getByText("Made by somebody who uses Reef. Reef did not check it.")).toBeVisible();
      await expect(innerArtifactFrame(page).locator("#greeting")).toHaveText("Public HTML ran");

      // 2. React (TSX + Tailwind + Recharts + Lucide)
      await page.goto(`${harness.appOrigin}/a#tok_react`);
      await expect(page.getByRole("heading", { level: 1 })).toHaveText("Public React");
      const reactInner = innerArtifactFrame(page);
      await expect(reactInner.getByText("Shared React")).toBeVisible();
      await reactInner.locator("#btn").click();
      await expect(reactInner.locator("#btn")).toHaveText("Count: 1");
      await expect(reactInner.locator(".recharts-wrapper")).toBeVisible();

      // 3. Mermaid
      await page.goto(`${harness.appOrigin}/a#tok_mermaid`);
      await expect(page.getByRole("heading", { level: 1 })).toHaveText("Public Diagram");
      await expect(innerArtifactFrame(page).locator("#root svg")).toBeVisible();
      await expect(innerArtifactFrame(page).locator("#root")).toContainText("Shared");

      // 4. SVG
      await page.goto(`${harness.appOrigin}/a#tok_svg`);
      await expect(page.getByRole("heading", { level: 1 })).toHaveText("Public SVG");
      await expect(page.locator(".artifact-image img")).toBeVisible();
      expect(await page.locator("iframe.artifact-frame").count()).toBe(0);

      // 5. Markdown (remote image becomes link and never hits sink)
      await page.goto(`${harness.appOrigin}/a#tok_md`);
      await expect(page.locator("h1.share-title")).toHaveText("Public Doc");
      await expect(page.locator(".artifact-document h1")).toHaveText("Shared doc");
      await expect(page.getByRole("link", { name: "Image: remote" })).toBeVisible();
      expect(harness.sinkRequests).toEqual([]);
      expect(pageErrors).toEqual([]);

      await context.close();
    });
  }

  test("token appears in no request address, Referer, storage, title, link or console", async ({ page }) => {
    const SECRET_TOKEN = "tok_secret_never_leak_9876543210abcdef12345";
    const consoleMessages: string[] = [];
    page.on("console", (msg) => consoleMessages.push(msg.text()));

    addLink({
      token: SECRET_TOKEN,
      title: "Private chart",
      description: "Check token hygiene",
      kind: "html",
      source: `<p id="ok">Visible</p>`,
      version: 2,
      created_at: "2026-12-24T10:00:00Z",
    });

    await page.goto(`${harness.appOrigin}/a#${SECRET_TOKEN}`);
    await expect(innerArtifactFrame(page).locator("#ok")).toHaveText("Visible");

    // Report this page with one of the four fixed reasons.
    await page.getByRole("button", { name: "Report this page" }).click();
    await page.getByLabel("Deception or impersonation").check();
    await page.getByRole("button", { name: "Send report" }).click();
    await expect(page.getByText("Thank you. Your report has been sent.")).toBeVisible();
    expect(harness.linkReports).toEqual([{ token: SECRET_TOKEN, reason: "deception" }]);

    // Token never appeared in any HTTP request URL or Referer header.
    for (const req of harness.allMainRequests) {
      expect(req.url).not.toContain(SECRET_TOKEN);
      expect(req.referer).not.toContain(SECRET_TOKEN);
    }

    // Token is not in localStorage, sessionStorage, document.title, links, or console.
    const clientState = await page.evaluate(() => ({
      title: document.title,
      local: JSON.stringify(window.localStorage),
      session: JSON.stringify(window.sessionStorage),
      hrefs: Array.from(document.querySelectorAll("a")).map((a) => a.getAttribute("href") ?? ""),
    }));
    expect(clientState.title).not.toContain(SECRET_TOKEN);
    expect(clientState.local).not.toContain(SECRET_TOKEN);
    expect(clientState.session).not.toContain(SECRET_TOKEN);
    expect(clientState.hrefs.join(" ")).not.toContain(SECRET_TOKEN);
    expect(consoleMessages.join("\n")).not.toContain(SECRET_TOKEN);
  });

  test("every refusal (missing, wrong, stopped, expired) shows the exact same text", async ({ page }) => {
    const EXPECTED = "This link does not work. It may have been stopped, or it has ended.";
    addLink({ token: "tok_stopped", title: "Gone", description: "", kind: "html", source: "<p>x</p>", version: 1, created_at: "2026-12-24T10:00:00Z", stopped: true });
    addLink({ token: "tok_expired", title: "Old", description: "", kind: "html", source: "<p>x</p>", version: 1, created_at: "2026-12-24T10:00:00Z", expired: true });

    const seen: string[] = [];
    for (const url of [
      `${harness.appOrigin}/a`,
      `${harness.appOrigin}/a#tok_does_not_exist`,
      `${harness.appOrigin}/a#tok_stopped`,
      `${harness.appOrigin}/a#tok_expired`,
    ]) {
      await page.goto(url);
      const notice = page.locator(".notice");
      await expect(notice).toBeVisible();
      const text = (await notice.textContent())?.trim() ?? "";
      seen.push(text);
      expect(await page.locator("iframe").count()).toBe(0);
    }
    expect(seen).toEqual([EXPECTED, EXPECTED, EXPECTED, EXPECTED]);

    // 429 uses the rate-limit wording instead of the refusal text.
    harness.rateLimitLinks = true;
    await page.goto(`${harness.appOrigin}/a#tok_anything`);
    await expect(
      page.getByText("Many people are opening shared pages right now. Try again in a minute."),
    ).toBeVisible();
  });

  test("a table of contents jumps to its heading and keeps the page", async ({ page }) => {
    const long = "Text.\n\n".repeat(80);
    addLink({ token: "tok_toc", title: "Plan", description: "Demo", kind: "markdown", source: `[Costs](#costs)\n\n${long}## Costs\n\nMuch.`, version: 1, created_at: "2026-12-24T10:00:00Z" });
    await page.goto(`${harness.appOrigin}/a#tok_toc`);
    await page.getByRole("link", { name: "Costs" }).click();
    await expect(page.getByRole("heading", { name: "Costs" })).toBeInViewport();
    expect(new URL(page.url()).hash).toBe("#tok_toc");
    await page.reload();
    await expect(page.locator("h1.share-title")).toHaveText("Plan");
  });

  test("public page falls back to source when view_origin is null", async ({ page }) => {
    harness.viewOriginEnabled = false;
    addLink({
      token: "tok_no_viewer",
      title: "Fallback HTML",
      description: "No viewer configured",
      kind: "html",
      source: "<h1>Raw source</h1>",
      version: 1,
      created_at: "2026-12-24T10:00:00Z",
    });

    await page.goto(`${harness.appOrigin}/a#tok_no_viewer`);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Fallback HTML");
    await expect(page.locator("iframe")).toHaveCount(0);
    await expect(page.locator("pre code")).toHaveText("<h1>Raw source</h1>");
  });
});

// ---------------------------------------------------------------------------
// App sharing dialog, share list, "Shared with you", and 409 conflict handling
// ---------------------------------------------------------------------------

test.describe("Stage 2 app flows — share dialog, list, Shared with you, and 409", () => {
  // West of UTC, so that a mix-up of time zones shows another day.
  test.use({ timezoneId: "America/New_York" });

  function seedOwnArtifact(id = "art-share-1"): TestArtifact {
    const artifact: TestArtifact = {
      id,
      space: "personal",
      title: "Launch checklist",
      description: "Tasks before go-live",
      artifact_kind: "markdown",
      source: "# Checklist\n\n- DNS\n- Deploy",
      version: 3,
      updated_at: "2026-12-24T10:00:00Z",
    };
    harness.setArtifact(artifact);
    return artifact;
  }

  test("Share opens in view on a long page, and Escape gives the page back", async ({ page }) => {
    seedOwnArtifact("art-share-view");
    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/art-share-view`);
    const share = page.getByRole("button", { name: "Share", exact: true });
    await share.press("Enter");
    const sheet = page.getByRole("dialog", { name: "Sharing" });
    await expect(sheet.getByLabel("Anyone with a link (view only)")).toBeInViewport();
    await expect(sheet.getByLabel("Anyone with a link (view only)")).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(sheet).toHaveCount(0);
    await expect(share).toBeFocused();

    // A new link is shown once: it must be in view, and Escape must not throw it away.
    await page.setViewportSize({ width: 390, height: 600 });
    await share.click();
    await page.getByRole("button", { name: "Create link" }).click();
    await expect(page.getByRole("button", { name: "Copy link" })).toBeInViewport();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("button", { name: "Copy link" })).toBeVisible();
    await sheet.getByRole("button", { name: "Close" }).click();
    await expect(sheet).toHaveCount(0);
  });

  test("writer creates link and email shares, sees list, stops a share, and blocked hides creation", async ({
    page,
  }) => {
    seedOwnArtifact("art-share-1");
    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/art-share-1`);
    await expect(page.locator("h1.reading-title")).toHaveText("Launch checklist");

    // Open Share panel and create a fixed-version link with an end date.
    await page.getByRole("button", { name: "Share", exact: true }).click();
    await page.getByLabel("This version (v3)").check();
    await page.getByLabel("Ends on a date").check();
    await page.getByLabel("End date", { exact: true }).fill("2027-01-15");
    await page.getByRole("button", { name: "Create link" }).click();

    await expect(
      page.getByText("This link cannot be shown again. Anyone who has it can open this artifact."),
    ).toBeVisible();
    await expect(page.getByRole("button", { name: "Copy link" })).toBeVisible();
    expect(harness.shareCreateBodies[0]).toEqual({
      email: null,
      level: "view",
      version: 3,
      expires_at: "2027-01-16T04:59:59.000Z",
    });

    // Switch to e-mail share with Edit: comment and edit disclose comment author names, and Edit locks version to latest.
    await page.getByLabel("One e-mail address").check();
    await page.getByLabel("Comment", { exact: true }).check();
    await expect(
      page.getByText("This person will see the names of people who comment."),
    ).toBeVisible();
    await page.getByLabel("E-mail address", { exact: true }).fill("colleague@example.com");
    await page.getByLabel("Edit").check();
    await expect(
      page.getByText("This person will see the names of people who comment."),
    ).toBeVisible();
    await expect(page.getByText("Edit always follows the latest version.")).toBeVisible();
    await page.getByLabel("No end date").check();
    await page.locator(".share-form").getByRole("button", { name: "Share" }).click();

    await expect(page.getByText(/Reef sends no e-mail/)).toBeVisible();
    await expect(page.locator(".share-created code").first()).toContainText("/app/artifacts");
    expect(harness.shareCreateBodies[1]).toEqual({
      email: "colleague@example.com",
      level: "edit",
      version: null,
      expires_at: null,
    });

    // Both live shares appear first; stopping the link moves it into closed Earlier shares and hides any new-link box.
    await expect(page.locator(".artifact-share-row")).toHaveCount(2);
    await page.locator(".artifact-share-row").first().getByRole("button", { name: "Stop" }).click();
    const earlier = page.locator("details.earlier-shares");
    await expect(earlier).toBeVisible();
    expect(await earlier.evaluate((el) => (el as HTMLDetailsElement).open)).toBe(false);
    await earlier.locator("summary").click();
    await expect(earlier).toContainText("(stopped)");
    await expect(earlier.getByRole("button", { name: "Stop" })).toHaveCount(0);

    // An ended share also lands in Earlier shares marked "(ended)" with no Stop button.
    harness.artifactShares.get("personal/art-share-1")!.push({
      id: "share-ended",
      email: "ended@example.com",
      level: "view",
      version: null,
      expires_at: "2020-01-01T00:00:00Z",
      created_at: "2019-12-01T00:00:00Z",
      created_by_name: "Test Reader",
      stopped_at: null,
    });
    await page.reload();
    await expect(page.locator("details.earlier-shares summary")).toContainText("Earlier shares (2)");
    await page.locator("details.earlier-shares summary").click();
    await expect(page.locator("details.earlier-shares")).toContainText("ended@example.com (ended)");
    await expect(page.locator("details.earlier-shares").getByRole("button", { name: "Stop" })).toHaveCount(0);

    // Non-writing member sees the list only (no Share or Stop buttons).
    harness.mayShare = false;
    await page.reload();
    await expect(page.locator(".artifact-share-row")).toHaveCount(3);
    await expect(page.getByRole("button", { name: "Share", exact: true })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Stop" })).toHaveCount(0);

    // Blocked artifact shows the blocked notice and hides Share even for a writer.
    harness.mayShare = true;
    harness.sharesBlocked = true;
    await page.reload();
    await expect(page.getByText("Sharing is blocked for this artifact.")).toBeVisible();
    await expect(page.getByRole("button", { name: "Share", exact: true })).toHaveCount(0);
  });

  test("Shared with you opens a shared artifact and handles 409 without losing text", async ({
    page,
  }) => {
    harness.sharedWithMe.set("sh-edit-1", {
      share_id: "sh-edit-1",
      title: "Shared budget",
      description: "Editable by partner",
      kind: "markdown",
      source: "# Budget\n\nRent: 900",
      version: 1,
      created_at: "2026-12-24T09:00:00Z",
      level: "edit",
    });

    await page.goto(`${harness.appOrigin}/app/artifacts`);
    await expect(page.getByRole("heading", { name: "Shared with you" })).toBeVisible();
    await page.getByRole("link", { name: /Shared budget/ }).click();
    await expect(page).toHaveURL(/\/app\/shared\/sh-edit-1$/);
    await expect(page.locator("h1.reading-title")).toHaveText("Shared budget");
    // No history tab and no space name.
    await expect(page.getByRole("button", { name: "History" })).toHaveCount(0);
    await expect(page.locator(".reading-meta")).not.toContainText("personal");

    // Edit the source, then simulate another person saving version 2 on the server.
    await page.getByRole("button", { name: "Edit", exact: true }).click();
    const textarea = page.getByLabel("Source", { exact: true });
    await textarea.fill("# Budget\n\nRent: 950");

    harness.sharedWithMe.set("sh-edit-1", {
      ...harness.sharedWithMe.get("sh-edit-1")!,
      version: 2,
      source: "# Budget\n\nRent: 920",
    });

    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText(/Someone saved version 2 while you were editing/)).toBeVisible();
    // Person's own text is preserved verbatim alongside the latest saved source.
    await expect(textarea).toHaveValue("# Budget\n\nRent: 950");
    await expect(page.locator(".shared-conflict code")).toContainText("Rent: 920");

    // Saving again sends expected_version: 2 and persists version 3.
    await page.getByRole("button", { name: "Save my version" }).click();
    await expect(page.getByText("Saved version 3.")).toBeVisible();
    expect(harness.sharedEditBodies[0]?.expected_version).toBe(1);
    expect(harness.sharedEditBodies[1]?.expected_version).toBe(2);

    // Switch back to Preview and confirm the saved text is shown.
    await page.getByRole("button", { name: "Preview", exact: true }).click();
    await expect(page.locator(".artifact-document")).toContainText("Rent: 950");
  });
});
