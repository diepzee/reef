/**
 * Cross-engine browser verification for Stage 3 comments (RUG-210):
 * - S3.1: Writers and named `comment`/`edit` recipients can comment, reply,
 *   resolve, and reopen; read-only space members read without write controls;
 *   named `view` recipients and public `/a#<token>` link visitors see nothing
 *   of comments and make no `/comments` requests.
 * - S3.2: Comments stay readable after the artifact changes, show their
 *   version when it differs from the one shown, and note when a quoted passage
 *   is gone from the shown version.
 * - Passage selection in Source, Markdown documents (including across inline
 *   formatting), and slides; no-passage comments on framed HTML and SVG images,
 *   with the framed artifact never seeing any comment.
 * - Cursor pagination, `may_write` when sharing is blocked, `comment` share
 *   level + name disclosure, untrusted text/HTML safety, long spaceless text
 *   layout safety on desktop (light) and phone (dark), draft survival + leave
 *   warning, and refusals/faults preserving typed text.
 */

import { expect, test, type Locator } from "@playwright/test";

import { ViewerTestHarness } from "./server";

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

/** Select a text range inside an element so `selectionchange` fires like a real drag. */
async function selectElementText(locator: Locator): Promise<void> {
  await locator.evaluate((el) => {
    const range = document.createRange();
    range.selectNodeContents(el);
    const sel = window.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(range);
    document.dispatchEvent(new Event("selectionchange"));
  });
}

test.describe("S3.1 & S3.2 — comments, passages, roles, and layout safety", () => {
  test("writer quotes passage from document, slides and source, replies, resolves, reopens; framed artifact sees no comment", async ({
    page,
  }) => {
    harness.setArtifact({
      id: "doc-c1",
      space: "personal",
      title: "Budget plan",
      description: "Q1 numbers",
      artifact_kind: "markdown",
      source: "# Budget\n\nRent is **900** per month.\n\nFood is 400.",
      version: 2,
      updated_at: "2026-12-24T10:00:00Z",
    });

    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/doc-c1`);
    await expect(page.locator("h1.reading-title")).toHaveText("Budget plan");

    // Select a paragraph spanning inline Markdown bold (`**900**`) and comment on it.
    await selectElementText(page.locator(".artifact-document p").first());
    const selBar = page.getByRole("region", { name: "Selected passage" });
    await expect(selBar).toBeVisible();
    await selBar.getByRole("button", { name: "Comment on selected text" }).click();

    await page.getByLabel("Add a comment").fill("Double-check this rent figure.");
    await page.getByRole("button", { name: "Comment", exact: true }).click();

    // Server received exact raw substring present in Markdown source.
    await expect.poll(() => harness.commentPostBodies[0]).toEqual({
      version: 2,
      text: "Double-check this rent figure.",
      quote: "Rent is **900** per month.",
      reply_to: null,
    });
    const thread = page.locator(".comment-thread").first();
    await expect(thread).toContainText("Rent is **900** per month.");
    await expect(thread).toContainText("Test Reader");
    await expect(thread).toContainText("Double-check this rent figure.");
    // Same version as shown -> no "On v2" badge.
    await expect(thread.locator(".comment-version")).toHaveCount(0);

    // Reply, resolve (folds into closed Resolved section), and reopen.
    await thread.getByRole("button", { name: "Reply" }).click();
    await thread.getByLabel(/Reply to Test Reader/).fill("Confirmed with landlord.");
    await thread.getByRole("button", { name: "Post reply" }).click();
    await expect(thread).toContainText("Confirmed with landlord.");

    await thread.getByRole("button", { name: "Resolve" }).click();
    const resolved = page.locator("details.resolved-comments");
    await expect(resolved).toBeVisible();
    expect(await resolved.evaluate((el) => (el as HTMLDetailsElement).open)).toBe(false);
    await resolved.locator("summary").click();
    await expect(resolved).toContainText("Double-check this rent figure.");
    await resolved.getByRole("button", { name: "Reopen" }).click();
    await expect(page.locator("details.resolved-comments")).toHaveCount(0);
    await expect(page.locator(".comment-thread").first()).toBeVisible();

    // Also select text in a slide and comment on it.
    harness.setArtifact({
      id: "slides-c1",
      space: "personal",
      title: "Team deck",
      description: "Two slides",
      artifact_kind: "slides",
      source: "# Opening\n\nTarget is 42 users.\n---\n# Second\n\nMore details.",
      version: 1,
      updated_at: "2026-12-24T10:00:00Z",
    });
    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/slides-c1`);
    await selectElementText(page.locator(".artifact-slide-card p").first());
    await page.getByRole("button", { name: "Comment on selected text" }).click();
    await page.getByLabel("Add a comment").fill("Raise this target.");
    await page.getByRole("button", { name: "Comment", exact: true }).click();
    await expect(page.locator(".comment-thread").first()).toContainText("Target is 42 users.");

    // Framed HTML page: comment without passage on Preview, and artifact code never sees any comment;
    // selecting text on Source tab still quotes a passage.
    harness.setArtifact({
      id: "html-c1",
      space: "personal",
      title: "Interactive widget",
      description: "Framed page",
      artifact_kind: "html",
      source: `<!doctype html><html><body><div id="status">clean</div><script>
        window.__seen = [];
        window.addEventListener("message", (e) => window.__seen.push(JSON.stringify(e.data)));
      </script></body></html>`,
      version: 1,
      updated_at: "2026-12-24T10:00:00Z",
    });
    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/html-c1`);
    const inner = page.frameLocator("iframe.artifact-frame").frameLocator("iframe");
    await expect(inner.locator("#status")).toHaveText("clean");
    await page.getByLabel("Add a comment").fill("Secret reviewer note");
    await page.getByRole("button", { name: "Comment", exact: true }).click();
    await expect(page.locator(".comment-thread").first()).toContainText("Secret reviewer note");
    // The framed artifact never saw or drew the comment text.
    const innerHtml = await inner.locator("body").innerHTML();
    expect(innerHtml).not.toContain("Secret reviewer note");

    // Source selection works on framed kinds too.
    await page.getByRole("button", { name: "Source", exact: true }).click();
    await selectElementText(page.locator("pre code"));
    await expect(page.getByRole("button", { name: "Comment on selected text" })).toBeVisible();

    // SVG image: comment without a passage on Preview (no passage selection bar).
    harness.setArtifact({
      id: "svg-c1",
      space: "personal",
      title: "Logo draft",
      description: "SVG image",
      artifact_kind: "svg",
      source: '<svg viewBox="0 0 20 20"><circle cx="10" cy="10" r="8" fill="#c4452b"/></svg>',
      version: 1,
      updated_at: "2026-12-24T10:00:00Z",
    });
    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/svg-c1`);
    await expect(page.locator(".artifact-image img")).toBeVisible();
    await page.getByLabel("Add a comment").fill("Make the circle slightly darker.");
    await page.getByRole("button", { name: "Comment", exact: true }).click();
    await expect(page.locator(".comment-thread").first()).toContainText("Make the circle slightly darker.");
  });

  test("roles and privacy: may_write when blocked, read-only member, named comment vs view share, and public link", async ({
    page,
  }) => {
    harness.setArtifact({
      id: "role-c1",
      space: "personal",
      title: "Roadmap",
      description: "Shared roadmap",
      artifact_kind: "markdown",
      source: "# Roadmap\n\nShip stage 3.",
      version: 1,
      updated_at: "2026-12-24T10:00:00Z",
    });
    harness.artifactComments.set("personal/role-c1", [
      {
        id: "c1",
        thread_id: "c1",
        version: 1,
        text: "Visible to members",
        quote: null,
        reply_to: null,
        created_at: "2026-12-24T10:00:00Z",
        resolved_at: null,
        state_changed_at: null,
        is_mine: false,
        from_space: true,
        author_name: "Ada",
      },
    ]);

    // 1. Blocked sharing + may_write: true -> Share hidden, Edit and commenting work.
    harness.sharesBlocked = true;
    harness.mayShare = false;
    harness.mayWrite = true;
    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/role-c1`);
    await expect(page.getByText("Sharing is blocked for this artifact.")).toBeVisible();
    await expect(page.getByRole("button", { name: "Share", exact: true })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Edit", exact: true })).toBeVisible();
    await expect(page.getByLabel("Add a comment")).toBeVisible();

    // 2. Read-only space member (may_write: false) -> reads comments, no composer/reply/resolve/Edit.
    harness.sharesBlocked = false;
    harness.mayShare = false;
    harness.mayWrite = false;
    await page.reload();
    await expect(page.locator(".comment-thread")).toContainText("Visible to members");
    await expect(page.getByLabel("Add a comment")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Reply" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Resolve" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Edit", exact: true })).toHaveCount(0);

    // 3. Named comment share -> comments work, no Edit tab.
    harness.sharedWithMe.set("sh-comment", {
      share_id: "sh-comment",
      title: "Shared Roadmap",
      description: "Comment access",
      kind: "markdown",
      source: "# Roadmap\n\nShip stage 3.",
      version: 1,
      created_at: "2026-12-24T10:00:00Z",
      level: "comment",
    });
    await page.goto(`${harness.appOrigin}/app/shared/sh-comment`);
    await expect(page.getByRole("button", { name: "Edit", exact: true })).toHaveCount(0);
    await page.getByLabel("Add a comment").fill("Commenter note");
    await page.getByRole("button", { name: "Comment", exact: true }).click();
    await expect(page.locator(".comment-thread")).toContainText("Commenter note");

    // 4. Named view share -> zero comment UI and zero /comments requests.
    harness.resetLogs();
    harness.sharedWithMe.set("sh-view", {
      share_id: "sh-view",
      title: "View Roadmap",
      description: "View only",
      kind: "markdown",
      source: "# Roadmap\n\nShip stage 3.",
      version: 1,
      created_at: "2026-12-24T10:00:00Z",
      level: "view",
    });
    await page.goto(`${harness.appOrigin}/app/shared/sh-view`);
    await expect(page.locator("h1.reading-title")).toHaveText("View Roadmap");
    await expect(page.locator(".artifact-comments")).toHaveCount(0);
    expect(harness.allMainRequests.some((r) => r.url.includes("/comments"))).toBe(false);

    // 5. Public /a#<token> link -> zero comment UI and zero /comments requests.
    harness.resetLogs();
    harness.shareLinks.set("tok_public_c", {
      token: "tok_public_c",
      title: "Public Roadmap",
      description: "Link visitor",
      kind: "markdown",
      source: "# Roadmap\n\nShip stage 3.",
      version: 1,
      created_at: "2026-12-24T10:00:00Z",
    });
    await page.goto(`${harness.appOrigin}/a#tok_public_c`);
    await expect(page.locator("h1.share-title")).toHaveText("Public Roadmap");
    await expect(page.locator(".artifact-comments")).toHaveCount(0);
    expect(harness.allMainRequests.some((r) => r.url.includes("/comments"))).toBe(false);
  });

  const MODES: Array<{ label: string; colorScheme: "light" | "dark"; viewport: { width: number; height: number } }> = [
    { label: "light desktop", colorScheme: "light", viewport: { width: 1280, height: 800 } },
    { label: "dark phone", colorScheme: "dark", viewport: { width: 390, height: 844 } },
  ];

  for (const mode of MODES) {
    test(`S3.2 version change, missing quote, pagination, untrusted text and long words stay safe (${mode.label})`, async ({
      browser,
    }) => {
      const context = await browser.newContext({
        colorScheme: mode.colorScheme,
        viewport: mode.viewport,
      });
      const page = await context.newPage();

      const longName = "VeryLongDisplayNameWithoutAnySpaces".repeat(5);
      const longWord = "SuperLongCommentTokenWithoutAnySpaces".repeat(7);

      harness.setArtifact({
        id: "ver-c1",
        space: "personal",
        title: "Policy draft",
        description: "Updated text",
        artifact_kind: "markdown",
        source: "# Policy\n\nNew wording only.",
        version: 2,
        updated_at: "2026-12-24T11:00:00Z",
      });
      harness.commentsPageSize = 2;
      harness.artifactComments.set("personal/ver-c1", [
        {
          id: "c1",
          thread_id: "c1",
          version: 1,
          quote: "<script>window.__qXss=1</script>Old deleted sentence",
          text: `<img src=x onerror="window.__cXss=1"> ${longWord}`,
          reply_to: null,
          created_at: "2026-12-24T09:00:00Z",
          resolved_at: null,
          state_changed_at: null,
          is_mine: false,
          from_space: true,
          author_name: `<b>${longName}</b>`,
        },
        {
          id: "c2",
          thread_id: "c1",
          version: 1,
          quote: null,
          text: "Reply by departed member",
          reply_to: "c1",
          created_at: "2026-12-24T09:30:00Z",
          resolved_at: null,
          state_changed_at: null,
          is_mine: false,
          from_space: false,
          author_name: null,
        },
        {
          id: "c3",
          thread_id: "c3",
          version: 2,
          quote: "New wording only.",
          text: "Loaded on page two",
          reply_to: null,
          created_at: "2026-12-24T10:30:00Z",
          resolved_at: null,
          state_changed_at: null,
          is_mine: false,
          from_space: true,
          author_name: "Grace",
        },
      ]);

      await page.goto(`${harness.appOrigin}/app/s/personal/artifact/ver-c1`);
      const firstThread = page.locator(".comment-thread").first();
      await expect(firstThread).toContainText("On v1");
      await expect(firstThread).toContainText("This passage is no longer in this version.");
      await expect(firstThread).toContainText("<script>window.__qXss=1</script>Old deleted sentence");
      await expect(firstThread).toContainText(`<b>${longName}</b>`);
      await expect(firstThread).toContainText("Someone who left");

      // Zero XSS execution and zero injected HTML elements inside comments.
      expect(await page.locator(".artifact-comments script, .artifact-comments img").count()).toBe(0);
      expect(
        await page.evaluate(
          () => (window as unknown as { __qXss?: number; __cXss?: number }).__qXss ?? (window as unknown as { __cXss?: number }).__cXss,
        ),
      ).toBeUndefined();

      // Long spaceless name and body do not break the layout horizontally.
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(overflow).toBeLessThanOrEqual(1);

      // Cursor pagination loads the remaining comment.
      await page.getByRole("button", { name: "Load more comments (1 left)" }).click();
      await expect(page.locator(".artifact-comments")).toContainText("Loaded on page two");
      await expect(page.getByRole("button", { name: /Load more/ })).toHaveCount(0);

      await context.close();
    });
  }

  test("draft comment survives tab switches, warns before leaving, and refusals/faults keep typed text", async ({
    page,
  }) => {
    harness.sharedWithMe.set("sh-draft", {
      share_id: "sh-draft",
      title: "Draft target",
      description: "Check refusals and drafts",
      kind: "markdown",
      source: "# Target\n\nParagraph.",
      version: 1,
      created_at: "2026-12-24T10:00:00Z",
      level: "edit",
    });

    // Simulate a 503 load fault first: must offer Try again and NOT say the share ended.
    harness.commentsLoadError = { status: 503, error: "unavailable" };
    await page.goto(`${harness.appOrigin}/app/shared/sh-draft`);
    const loadAlert = page.locator(".artifact-comments [role='alert']");
    await expect(loadAlert).toContainText("Check your connection");
    await expect(loadAlert).not.toContainText("stopped");
    harness.commentsLoadError = null;
    await loadAlert.getByRole("button", { name: "Try again" }).click();
    await expect(page.locator(".artifact-comments")).toContainText("No comments yet.");

    // Type a draft comment, switch tabs (Source -> Edit -> Preview): draft survives.
    const box = page.getByLabel("Add a comment");
    await box.fill("Keep this unsaved comment.");
    await page.getByRole("button", { name: "Source", exact: true }).click();
    await expect(box).toHaveValue("Keep this unsaved comment.");
    await page.getByRole("button", { name: "Edit", exact: true }).click();
    await expect(box).toHaveValue("Keep this unsaved comment.");
    await page.getByRole("button", { name: "Preview", exact: true }).click();
    await expect(box).toHaveValue("Keep this unsaved comment.");

    // Leaving with an unsaved comment asks first; dismissing stays on page.
    let promptText = "";
    page.once("dialog", async (dialog) => {
      promptText = dialog.message();
      await dialog.dismiss();
    });
    await page.locator(".page-bar-crumb").click();
    expect(promptText).toContain("unsaved changes");
    await expect(page).toHaveURL(/\/app\/shared\/sh-draft$/);
    await expect(box).toHaveValue("Keep this unsaved comment.");

    // 429 rate limit keeps typed text and shows server detail.
    harness.commentsPostError = {
      status: 429,
      error: "rate_limited",
      detail: "Hourly comment limit reached.",
    };
    await page.getByRole("button", { name: "Comment", exact: true }).click();
    await expect(page.locator(".comment-error")).toContainText("Hourly comment limit reached.");
    await expect(box).toHaveValue("Keep this unsaved comment.");

    // 404 after stopped share keeps typed text and says share is no longer available.
    harness.commentsPostError = { status: 404, error: "not_found" };
    await page.getByRole("button", { name: "Comment", exact: true }).click();
    await expect(page.locator(".comment-error")).toContainText("This share is no longer available.");
    await expect(box).toHaveValue("Keep this unsaved comment.");

    // 503 server fault keeps typed text and does NOT call it a stopped share.
    harness.commentsPostError = { status: 503, error: "unavailable" };
    await page.getByRole("button", { name: "Comment", exact: true }).click();
    const faultErr = page.locator(".comment-error");
    await expect(faultErr).toContainText("Check your connection");
    await expect(faultErr).not.toContainText("stopped");
    await expect(box).toHaveValue("Keep this unsaved comment.");
  });
});
