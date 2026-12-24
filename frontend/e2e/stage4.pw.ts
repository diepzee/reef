/**
 * Cross-engine browser verification for Stage 4 (RUG-210):
 * - S4.4: `slides` and `sheet` artifacts in the app, in "Shared with you",
 *   and on the public `/a#<token>` page, including cells holding HTML/script
 *   and a 100,000-character formula sheet that must not hang the tab.
 * - S4.1: Hand-editing every kind (`markdown`, `slides`, `sheet`, `html`,
 *   `svg`, `mermaid`, `react`), grid editing (formula bar, add/remove row &
 *   column, pasting a spreadsheet block, saving raw formulas), draft survival
 *   across tabs, unsaved-change leave warning, and 409 conflict preservation.
 */

import { expect, test } from "@playwright/test";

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

// ---------------------------------------------------------------------------
// S4.4: slides and sheet in the app, Shared with you, and public /a
// ---------------------------------------------------------------------------

test.describe("S4.4 — slides and sheet across app, Shared with you, and /a", () => {
  test("slides show one at a time with buttons, keyboard, full window, and safe Markdown everywhere", async ({
    page,
  }) => {
    const slidesSource = [
      `# Kickoff\n\n<script>window.__slideXss = true;</script>\n![leak](${harness.sinkOrigin}/slide.png)\n\n[Jump](#agenda)\n\n## Agenda`,
      `# Plan\n\nSecond slide content`,
      `# Wrap\n\nFinal slide`,
    ].join("\n---\n");

    harness.setArtifact({
      id: "deck-1",
      space: "personal",
      title: "Q1 Deck",
      description: "Three slides",
      artifact_kind: "slides",
      source: slidesSource,
      version: 1,
      updated_at: "2026-12-24T10:00:00Z",
    });

    // 1. In the app
    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/deck-1`);
    await expect(page.locator("h1.reading-title")).toHaveText("Q1 Deck");
    await expect(page.locator(".artifact-slide-card")).toContainText("Kickoff");
    await expect(page.locator(".artifact-slides-count")).toHaveText("Slide 1 of 3");
    expect(await page.evaluate(() => (window as unknown as { __slideXss?: boolean }).__slideXss)).toBeUndefined();
    expect(harness.sinkRequests).toEqual([]);

    await page.getByRole("button", { name: "Next" }).click();
    await expect(page.locator(".artifact-slide-card")).toContainText("Second slide content");
    await expect(page.locator(".artifact-slides-count")).toHaveText("Slide 2 of 3");

    await page.keyboard.press("ArrowRight");
    await expect(page.locator(".artifact-slide-card")).toContainText("Final slide");
    await page.keyboard.press("ArrowLeft");
    await expect(page.locator(".artifact-slide-card")).toContainText("Second slide content");

    // Full window opens and closes cleanly.
    await page.getByRole("button", { name: "Full window" }).click();
    await expect(page.getByRole("dialog", { name: "Q1 Deck" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);

    // 2. In Shared with you
    harness.sharedWithMe.set("sh-deck", {
      share_id: "sh-deck",
      title: "Shared Deck",
      description: "Three slides",
      kind: "slides",
      source: slidesSource,
      version: 1,
      created_at: "2026-12-24T10:00:00Z",
      level: "view",
    });
    await page.goto(`${harness.appOrigin}/app/shared/sh-deck`);
    await expect(page.locator(".artifact-slide-card")).toContainText("Kickoff");
    await page.getByRole("button", { name: "Next" }).click();
    await expect(page.locator(".artifact-slide-card")).toContainText("Second slide content");

    // 3. On the public /a#<token> page; in-slide #anchor leaves the token untouched.
    harness.shareLinks.set("tok_slides", {
      token: "tok_slides",
      title: "Public Deck",
      description: "Three slides",
      kind: "slides",
      source: slidesSource,
      version: 1,
      created_at: "2026-12-24T10:00:00Z",
    });
    await page.goto(`${harness.appOrigin}/a#tok_slides`);
    await expect(page.locator(".artifact-slide-card")).toContainText("Kickoff");
    await page.getByRole("link", { name: "Jump" }).click();
    expect(new URL(page.url()).hash).toBe("#tok_slides");
    await page.getByRole("button", { name: "Next" }).click();
    await expect(page.locator(".artifact-slide-card")).toContainText("Second slide content");
    expect(harness.sinkRequests).toEqual([]);
  });

  test("sheet shows row numbers, column letters, Excel formulas, and keeps HTML/script cells inert everywhere", async ({
    page,
  }) => {
    const xssScript = "<script>window.__sheetXss = 1;</script>";
    const xssImg = `<img src="${harness.sinkOrigin}/xss.png" onerror="window.__sheetXss = 2">`;
    const sheetCsv = [
      "Item,Value,Extra",
      `Rent,100,"${xssScript}"`,
      `Food,,"${xssImg.replaceAll('"', '""')}"`,
      `Power,200,=B2+B4`,
      `Checks,=-2^2,"=""a""=""A"""`,
      `Stats,=AVERAGE(B2:B4),"=ROUND(2.5,0)"`,
      `Errors,=10/0,=NOPE(1)`,
      `Cycle,=C8,=B8`,
    ].join("\n");

    harness.setArtifact({
      id: "sheet-1",
      space: "personal",
      title: "Budget Sheet",
      description: "Monthly numbers",
      artifact_kind: "sheet",
      source: sheetCsv,
      version: 1,
      updated_at: "2026-12-24T10:00:00Z",
    });

    async function assertSheetSafeAndEvaluated() {
      const table = page.locator("table.artifact-sheet");
      await expect(table).toBeVisible();
      // Column letters and row numbers
      await expect(table.locator("thead th.sheet-col-head")).toHaveText(["A", "B", "C"]);
      await expect(table.locator("tbody th.sheet-row-head").first()).toHaveText("1");
      // Evaluated Excel formulas
      await expect(table).toContainText("300"); // =B2+B4
      await expect(table).toContainText("4"); // =-2^2
      await expect(table).toContainText("TRUE"); // ="a"="A"
      await expect(table).toContainText("150"); // =AVERAGE(B2:B4) skipping empty B3
      await expect(table).toContainText("#DIV/0!");
      await expect(table).toContainText("#NAME?");
      await expect(table).toContainText("#CIRC!");
      // HTML / script cells are rendered strictly as text, never parsed as DOM
      await expect(table).toContainText(xssScript);
      await expect(table).toContainText(xssImg);
      expect(await table.locator("script, img").count()).toBe(0);
      expect(await page.evaluate(() => (window as unknown as { __sheetXss?: number }).__sheetXss)).toBeUndefined();
      expect(harness.sinkRequests).toEqual([]);
    }

    // 1. In the app
    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/sheet-1`);
    await assertSheetSafeAndEvaluated();

    // 2. In Shared with you
    harness.sharedWithMe.set("sh-sheet", {
      share_id: "sh-sheet",
      title: "Shared Sheet",
      description: "Monthly numbers",
      kind: "sheet",
      source: sheetCsv,
      version: 1,
      created_at: "2026-12-24T10:00:00Z",
      level: "view",
    });
    await page.goto(`${harness.appOrigin}/app/shared/sh-sheet`);
    await assertSheetSafeAndEvaluated();

    // 3. On public /a#<token>
    harness.shareLinks.set("tok_sheet", {
      token: "tok_sheet",
      title: "Public Sheet",
      description: "Monthly numbers",
      kind: "sheet",
      source: sheetCsv,
      version: 1,
      created_at: "2026-12-24T10:00:00Z",
    });
    await page.goto(`${harness.appOrigin}/a#tok_sheet`);
    await assertSheetSafeAndEvaluated();
  });

  test("100,000-character sheet full of formulas over large ranges does not hang the page", async ({
    page,
  }) => {
    const lines: string[] = [];
    for (let r = 0; r < 500; r += 1) {
      const cols: string[] = [];
      for (let c = 0; c < 5; c += 1) cols.push(String(r + c + 1));
      for (let c = 0; c < 5; c += 1) cols.push("=SUM(A1:E500)+AVERAGE(A1:E500)+COUNT(A1:E500)");
      lines.push(cols.join(","));
    }
    const bigCsv = lines.join("\n");
    expect(bigCsv.length).toBeGreaterThan(100_000);

    harness.setArtifact({
      id: "sheet-big",
      space: "personal",
      title: "Huge Formula Sheet",
      description: "Whole-sheet cap check",
      artifact_kind: "sheet",
      source: bigCsv,
      version: 1,
      updated_at: "2026-12-24T10:00:00Z",
    });

    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/sheet-big`);
    const table = page.locator("table.artifact-sheet");
    await expect(table).toBeVisible({ timeout: 5000 });
    await expect(table).toContainText("#CALC!");

    // Confirm the browser tab stayed responsive by switching to Source.
    await page.getByRole("button", { name: "Source", exact: true }).click();
    await expect(page.locator("pre code")).toContainText("=SUM(A1:E500)");
  });
});

// ---------------------------------------------------------------------------
// S4.1: Editing each kind, grid editing, conflicts, tab persistence, leave guard
// ---------------------------------------------------------------------------

test.describe("S4.1 — hand editing, grid editing, conflicts, and unsaved guards", () => {
  test("edits markdown, slides, and html with draft preview; non-writers see no Edit", async ({
    page,
  }) => {
    harness.setArtifact({
      id: "doc-1",
      space: "personal",
      title: "Notes",
      description: "Meeting notes",
      artifact_kind: "markdown",
      source: "# Initial",
      version: 1,
      updated_at: "2026-12-24T10:00:00Z",
    });

    // Non-writer sees no Edit button.
    harness.mayShare = false;
    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/doc-1`);
    await expect(page.locator("h1.reading-title")).toHaveText("Notes");
    await expect(page.getByRole("button", { name: "Edit", exact: true })).toHaveCount(0);

    // Writer sees Edit, previews draft, keeps draft across tabs, and saves.
    harness.mayShare = true;
    await page.reload();
    await page.getByRole("button", { name: "Edit", exact: true }).click();
    await page.getByLabel("Source", { exact: true }).fill("# Revised notes\n\nSaved by hand.");
    await page.getByRole("button", { name: "Preview draft" }).click();
    await expect(page.locator(".artifact-editor-preview")).toContainText("Revised notes");
    await page.getByRole("button", { name: "Edit draft" }).click();

    // Switching tabs keeps the draft and shows the disclosure on Preview.
    await page.getByRole("button", { name: "Preview", exact: true }).click();
    await expect(page.getByText(/Your changes are not saved yet/)).toBeVisible();
    await page.getByRole("button", { name: "Edit", exact: true }).click();
    await expect(page.getByLabel("Source", { exact: true })).toHaveValue("# Revised notes\n\nSaved by hand.");

    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Saved version 2.")).toBeVisible();
    expect(harness.artifactEditBodies[0]).toEqual({
      expected_version: 1,
      title: "Notes",
      description: "Meeting notes",
      source: "# Revised notes\n\nSaved by hand.",
    });

    // HTML artifact edits source with live viewer draft preview.
    harness.setArtifact({
      id: "html-1",
      space: "personal",
      title: "Widget",
      description: "HTML widget",
      artifact_kind: "html",
      source: "<h2 id='w'>Before</h2>",
      version: 1,
      updated_at: "2026-12-24T10:00:00Z",
    });
    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/html-1`);
    await page.getByRole("button", { name: "Edit", exact: true }).click();
    await page.getByLabel("Source", { exact: true }).fill("<h2 id='w'>After edit</h2>");
    await page.getByRole("button", { name: "Preview draft" }).click();
    await expect(
      page.frameLocator(".artifact-editor-preview iframe.artifact-frame").frameLocator("iframe").locator("#w"),
    ).toHaveText("After edit");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Saved version 2.")).toBeVisible();

    // SVG artifact edits source with live image draft preview.
    harness.setArtifact({
      id: "svg-1",
      space: "personal",
      title: "Badge",
      description: "SVG badge",
      artifact_kind: "svg",
      source: '<svg viewBox="0 0 10 10"><rect width="10" height="10" fill="red"/></svg>',
      version: 1,
      updated_at: "2026-12-24T10:00:00Z",
    });
    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/svg-1`);
    await page.getByRole("button", { name: "Edit", exact: true }).click();
    await page
      .getByLabel("Source", { exact: true })
      .fill('<svg viewBox="0 0 10 10"><rect width="10" height="10" fill="blue"/></svg>');
    await page.getByRole("button", { name: "Preview draft" }).click();
    await expect(page.locator(".artifact-editor-preview .artifact-image img")).toBeVisible();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Saved version 2.")).toBeVisible();

    // Mermaid artifact edits source with live diagram draft preview.
    harness.setArtifact({
      id: "mermaid-1",
      space: "personal",
      title: "Flow",
      description: "Mermaid diagram",
      artifact_kind: "mermaid",
      source: "graph TD\n  A[Start] --> B[End]",
      version: 1,
      updated_at: "2026-12-24T10:00:00Z",
    });
    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/mermaid-1`);
    await page.getByRole("button", { name: "Edit", exact: true }).click();
    await page.getByLabel("Source", { exact: true }).fill("graph TD\n  A[Start] --> B[EditedNode]");
    await page.getByRole("button", { name: "Preview draft" }).click();
    await expect(
      page.frameLocator(".artifact-editor-preview iframe.artifact-frame").frameLocator("iframe").locator("#root"),
    ).toContainText("EditedNode");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Saved version 2.")).toBeVisible();

    // React artifact edits source with live viewer draft preview.
    harness.setArtifact({
      id: "react-1",
      space: "personal",
      title: "Counter",
      description: "React component",
      artifact_kind: "react",
      source: "export default function App() { return <div id='r'>Old</div>; }",
      version: 1,
      updated_at: "2026-12-24T10:00:00Z",
    });
    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/react-1`);
    await page.getByRole("button", { name: "Edit", exact: true }).click();
    await page
      .getByLabel("Source", { exact: true })
      .fill("export default function App() { return <div id='r'>Edited React</div>; }");
    await page.getByRole("button", { name: "Preview draft" }).click();
    await expect(
      page.frameLocator(".artifact-editor-preview iframe.artifact-frame").frameLocator("iframe").locator("#r"),
    ).toHaveText("Edited React");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Saved version 2.")).toBeVisible();
  });

  test("sheet grid editor edits formulas, adds/removes rows and columns, pastes a block, and saves formulas verbatim", async ({
    page,
  }) => {
    harness.setArtifact({
      id: "sheet-edit",
      space: "personal",
      title: "Forecast",
      description: "Editable grid",
      artifact_kind: "sheet",
      source: "Item,Monthly\nRent,100\nYear,=B2*12",
      version: 1,
      updated_at: "2026-12-24T10:00:00Z",
    });

    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/sheet-edit`);
    await page.getByRole("button", { name: "Edit", exact: true }).click();

    // Cell B3 shows computed result at rest, raw formula when focused.
    const b3 = page.getByLabel("Cell B3");
    await expect(b3).toHaveValue("1200");
    await b3.focus();
    await expect(b3).toHaveValue("=B2*12");
    await expect(page.getByLabel("Formula or value")).toHaveValue("=B2*12");

    // Paste a 2x2 tab-separated block from a spreadsheet into A2.
    const a2 = page.getByLabel("Cell A2");
    await a2.focus();
    await a2.evaluate((el) => {
      const evt = new Event("paste", { bubbles: true, cancelable: true });
      Object.defineProperty(evt, "clipboardData", {
        value: {
          getData: (type: string) => (type === "text/plain" ? "Food\t50\nGas\t=B2*4" : ""),
        },
      });
      el.dispatchEvent(evt);
    });
    await expect(page.getByLabel("Cell A2")).toHaveValue("Food");
    await expect(page.getByLabel("Cell B2")).toHaveValue("50");
    // B3 now evaluates =B2*4 -> 200 at rest.
    await expect(page.getByLabel("Cell B3")).toHaveValue("200");

    // Add and remove row/column.
    await page.getByRole("button", { name: "Add row" }).click();
    await expect(page.getByLabel("Cell A4")).toBeVisible();
    await page.getByLabel("Cell A4").focus();
    await page.getByRole("button", { name: "Remove row" }).click();
    await expect(page.getByLabel("Cell A4")).toHaveCount(0);

    await page.getByRole("button", { name: "Add column" }).click();
    await expect(page.getByLabel("Cell C1")).toBeVisible();
    await page.getByLabel("Cell C1").focus();
    await page.getByRole("button", { name: "Remove column" }).click();
    await expect(page.getByLabel("Cell C1")).toHaveCount(0);

    // Save: source stores raw formulas, never computed values.
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Saved version 2.")).toBeVisible();
    const sentSource = String(harness.artifactEditBodies[0]?.source ?? "");
    expect(sentSource).toContain("=B2*4");
    expect(sentSource).not.toContain("200");

    // Same grid editor works on a shared artifact with edit access.
    harness.sharedWithMe.set("sh-sheet-edit", {
      share_id: "sh-sheet-edit",
      title: "Shared Forecast",
      description: "Partner sheet",
      kind: "sheet",
      source: "Item,Cost\nDesk,80\nDouble,=B2*2",
      version: 1,
      created_at: "2026-12-24T10:00:00Z",
      level: "edit",
    });
    await page.goto(`${harness.appOrigin}/app/shared/sh-sheet-edit`);
    await page.getByRole("button", { name: "Edit", exact: true }).click();
    await expect(page.getByLabel("Cell B3")).toHaveValue("160");
    await page.getByLabel("Cell B2").fill("90");
    await page.getByLabel("Cell A1").focus();
    await expect(page.getByLabel("Cell B3")).toHaveValue("180");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Saved version 2.")).toBeVisible();
    expect(String(harness.sharedEditBodies[0]?.source ?? "")).toContain("=B2*2");
  });

  test("409 conflict on own artifact preserves draft and shows every differing field; leaving asks first", async ({
    page,
  }) => {
    harness.setArtifact({
      id: "conflict-1",
      space: "personal",
      title: "Plan",
      description: "First version",
      artifact_kind: "slides",
      source: "# One\n---\n# Two",
      version: 1,
      updated_at: "2026-12-24T10:00:00Z",
    });

    await page.goto(`${harness.appOrigin}/app/s/personal/artifact/conflict-1`);
    await page.getByRole("button", { name: "Edit", exact: true }).click();
    const textarea = page.getByLabel("Source", { exact: true });
    await textarea.fill("# One\n---\n# My edit");

    // Leaving with unsaved changes asks first; cancelling keeps the person on the page.
    let dialogMessage = "";
    page.once("dialog", async (dialog) => {
      dialogMessage = dialog.message();
      await dialog.dismiss();
    });
    await page.locator(".page-bar-crumb").click();
    expect(dialogMessage).toContain("unsaved changes");
    await expect(page).toHaveURL(/\/artifact\/conflict-1$/);
    await expect(textarea).toHaveValue("# One\n---\n# My edit");

    // Simulate another person saving v2 with different title, description, and source.
    harness.setArtifact({
      id: "conflict-1",
      space: "personal",
      title: "Plan (revised)",
      description: "Second version",
      artifact_kind: "slides",
      source: "# One\n---\n# Their edit",
      version: 2,
      updated_at: "2026-12-24T10:05:00Z",
    });

    await page.getByRole("button", { name: "Save", exact: true }).click();
    const alert = page.locator(".shared-conflict");
    await expect(alert).toBeVisible();
    await expect(alert).toContainText("Someone saved version 2");
    await expect(alert).toContainText("Latest title: Plan (revised)");
    await expect(alert).toContainText("Latest description: Second version");
    await expect(alert).toContainText("# Their edit");
    await expect(textarea).toHaveValue("# One\n---\n# My edit");

    // Saving again applies cleanly as v3.
    await page.getByRole("button", { name: "Save my version" }).click();
    await expect(page.getByText("Saved version 3.")).toBeVisible();
    expect(harness.artifactEditBodies[0]?.expected_version).toBe(1);
    expect(harness.artifactEditBodies[1]?.expected_version).toBe(2);
  });

  test("review fixes: Enter/Escape cell focus, Back button guard, Download menu without prompt, and >50k-cell public sheet", async ({
    page,
  }) => {
    harness.setArtifact({
      id: "sheet-keys",
      space: "personal",
      title: "Keyboard Sheet",
      description: "Focus and download check",
      artifact_kind: "sheet",
      source: "Item,Val\nRent,=10+5\nDouble,=B2*2",
      version: 1,
      updated_at: "2026-12-24T10:00:00Z",
    });

    // Navigate from /app/artifacts so browser Back has a real previous history entry.
    await page.goto(`${harness.appOrigin}/app/artifacts`);
    await page.getByRole("link", { name: /Keyboard Sheet/ }).click();
    await expect(page).toHaveURL(/\/artifact\/sheet-keys$/);
    await page.getByRole("button", { name: "Edit", exact: true }).click();

    // Point 1: Enter moves real focus to cell below; last row stays editing; Escape blurs; formula bar Enter moves below without submitting.
    const b2 = page.getByLabel("Cell B2");
    const b3 = page.getByLabel("Cell B3");
    await b2.focus();
    await expect(b2).toHaveValue("=10+5");
    await page.keyboard.press("Enter");
    await expect(b3).toBeFocused();
    await expect(b3).toHaveValue("=B2*2");
    await page.keyboard.press("Enter");
    await expect(b3).toBeFocused();
    await expect(b3).toHaveValue("=B2*2");
    await page.keyboard.press("Escape");
    await expect(b3).not.toBeFocused();
    await expect(b3).toHaveValue("30");

    await b2.focus();
    const formulaBar = page.getByLabel("Formula or value");
    await formulaBar.focus();
    await page.keyboard.press("Enter");
    await expect(b3).toBeFocused();
    expect(harness.artifactEditBodies.length).toBe(0);

    // Make the draft dirty so Points 9 and 10 exercise the unsaved guard.
    await page.getByLabel("Cell A2").fill("Changed");

    // Point 10: Download menu starts download without triggering the unsaved confirm prompt.
    let unexpectedDialogs = 0;
    const onDialog = async (dialog: { dismiss: () => Promise<void> }) => {
      unexpectedDialogs += 1;
      await dialog.dismiss();
    };
    page.on("dialog", onDialog);
    const downloadPromise = page.waitForEvent("download");
    await page.locator(".artifact-download summary").click();
    await page.getByRole("button", { name: "Source text" }).click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toContain(".txt");
    expect(unexpectedDialogs).toBe(0);
    page.off("dialog", onDialog);

    // Point 9: Browser Back button warns when dirty; cancelling keeps the person on the page with draft intact.
    const backDialogPromise = page.waitForEvent("dialog");
    const backNav = page.goBack();
    const backDialog = await backDialogPromise;
    expect(backDialog.message()).toContain("unsaved changes");
    await backDialog.dismiss();
    await backNav;
    await expect(page).toHaveURL(/\/artifact\/sheet-keys$/);
    await expect(page.getByLabel("Cell A2")).toHaveValue("Changed");

    // Point 4: >50,000 padded cells on public /a link page shows too-large note without hanging.
    const wideCsv = Array.from({ length: 100 }, (_, r) =>
      r === 0 ? Array.from({ length: 600 }, () => "1").join(",") : "x",
    ).join("\n");
    harness.shareLinks.set("tok_wide_sheet", {
      token: "tok_wide_sheet",
      title: "Wide Sheet",
      description: "60k padded cells",
      kind: "sheet",
      source: wideCsv,
      version: 1,
      created_at: "2026-12-24T10:00:00Z",
    });
    page.once("dialog", async (dialog) => {
      await dialog.accept();
    });
    await page.goto(`${harness.appOrigin}/a#tok_wide_sheet`);
    await expect(page.getByText(/too large to show as a table/i)).toBeVisible();
  });
});
