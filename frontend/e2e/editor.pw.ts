/**
 * The engram editor in real browsers: what is typed, clicked and pasted ends
 * up in the text, and what nobody touched is saved exactly as it was.
 */

import { expect, test, type Page } from "@playwright/test";

import { ViewerTestHarness } from "./server";

const BODY = [
  "We ship from **main**.  ", // Two spaces at the end: a line break.
  "",
  "## When",
  "",
  "See [[grid.md]] and [the log](https://example.com/builds).\t",
  "",
  "- One",
  "  - Deeper",
  "* Other sign",
  "1) First",
  "",
  "- [ ] Not done",
  "- [x] Done",
  "",
  "```sh",
  "echo \"**not bold**\"   ",
  "```",
  "",
  "|Step|Time|",
  "|:--|-:|",
  "| Checks |20 min|",
  "",
  "![Chart](attachments/chart.png)",
  "[file](attachments/f1) [artifact](artifact/00000000-0000-4000-8000-000000000001)",
  "",
  "<b>html</b> \\*text\\* &amp; __under__",
  "",
  "***",
  "",
  "",
  "The end",
  "",
].join("\n");

interface Saved { body: string; title: string; tags: string[]; expected_version: number }

/** Serve the built app's data from here: one engram and an index. */
async function open(page: Page, body: string, { space = "personal", at = "e" } = {}): Promise<Saved[]> {
  const saved: Saved[] = [];
  const engram = { space, path: "cadence.md", title: "Cadence", tags: ["release"], version: 3, updated: "2026-12-27T10:00:00", last_editor: "Alex" };
  const listed = (path: string, title: string) => ({
    path, title, tags: [], description: "", updated: "2026-12-27T10:00:00", size: 1, version: 1, last_editor: null, references: [],
  });
  await page.route("**/api/**", (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname.startsWith("/api/engrams/")) {
      if (route.request().method() === "PUT") {
        saved.push(route.request().postDataJSON() as Saved);
        engram.version += 1;
      }
      return route.fulfill({ json: { ...engram, body: saved.at(-1)?.body ?? body } });
    }
    if (pathname === "/api/index") {
      return route.fulfill({
        json: {
          spaces: [
            { alias: "personal", version: 1, people: 1, attachments: [], engrams: [listed("cadence.md", "Cadence"), listed("grid.md", "Precision Grid")] },
            { alias: "team", version: 1, people: 2, attachments: [], engrams: [listed("ops/triage.md", "Incident triage")] },
          ],
        },
      });
    }
    if (pathname.startsWith("/api/images/")) {
      return route.fulfill({ contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20"/>' });
    }
    if (pathname === "/api/me") return route.fulfill({ json: { person_id: "p", email: "a@example.com", display_name: "Alex", avatar: null } });
    if (pathname === "/api/folders") return route.fulfill({ json: { spaces: [] } });
    if (pathname === "/api/tags") return route.fulfill({ json: { tags: {} } });
    return route.fulfill({ json: {} });
  });
  await page.goto(`${harness.appOrigin}/app/s/${space}/${at}/cadence.md`);
  return saved;
}

const harness = new ViewerTestHarness();
test.beforeAll(() => harness.start());
test.afterAll(() => harness.stop());

const text = (page: Page) => page.getByRole("textbox", { name: "Body" });
const save = async (page: Page) => {
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("link", { name: "Edit" })).toBeVisible();
};

for (const [name, body] of [
  ["every kind of Markdown", BODY],
  ["Windows line endings", BODY.replaceAll("\n", "\r\n")],
  ["mixed line endings", "one\r\ntwo\nthree\r\n\r\n- four\r\n"],
] as const) {
  test(`saving without a change keeps the text: ${name}`, async ({ page }) => {
    const saved = await open(page, body);
    await text(page).click();
    // Go through all of it, so every mark shows and hides again.
    for (let down = 0; down < 40; down += 1) await page.keyboard.press("ArrowDown");
    // Only a change makes the editor hand over its text.
    await page.keyboard.type("x");
    await page.keyboard.press("Backspace");
    await save(page);
    expect(saved[0]!.body).toBe(body);
    expect(saved[0]!.expected_version).toBe(3);
  });

  test(`one word changes only that word: ${name}`, async ({ page }) => {
    const saved = await open(page, body);
    const word = body.includes("The end") ? "The end" : "three";
    await text(page).getByText(word).click();
    await page.keyboard.press("End");
    await page.keyboard.type("!");
    await save(page);
    expect(saved[0]!.body).toBe(body.replace(word, `${word}!`));
  });
}

test("marks show only where the cursor is", async ({ page }) => {
  await open(page, BODY);
  await expect(text(page)).not.toContainText("**main**");
  await expect(text(page)).not.toContainText("## When");
  await text(page).getByText("main").click();
  await expect(text(page)).toContainText("**main**");
  await text(page).getByText("When").click();
  await expect(text(page)).toContainText("## When");
  await expect(text(page)).not.toContainText("**main**");
});

test("a list goes on with Enter, and [[ offers engrams", async ({ page }) => {
  const saved = await open(page, "- One\n");
  await text(page).getByText("One").click();
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await page.keyboard.type("See [[inc");
  await expect(page.getByRole("option", { name: /Incident triage/ })).toBeVisible();
  // The editor ignores Enter for a moment, so a list that just opened is not chosen by accident.
  await page.waitForTimeout(150);
  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter");
  await page.keyboard.type("After");
  await save(page);
  expect(saved[0]!.body).toBe("- One\n- See [[team:ops/triage.md]]\nAfter\n");
});

test("a shared space is offered no engrams of the personal one", async ({ page }) => {
  await open(page, "Text\n", { space: "team" });
  await text(page).click();
  await page.getByRole("button", { name: "Link to an engram" }).click();
  await expect(page.getByRole("option", { name: /Incident triage/ })).toBeVisible();
  await expect(page.getByRole("option", { name: /Precision Grid/ })).toHaveCount(0);
});

test("boxes are ticked with a click, and the toolbar writes Markdown", async ({ page }) => {
  const saved = await open(page, "Title\n\nplain words\n\n- [ ] Not done\n");
  await page.getByRole("checkbox", { name: "Not done" }).click();
  await expect(page.getByRole("checkbox", { name: "Not done" })).toBeChecked();
  await text(page).getByText("Title").click();
  await page.getByRole("button", { name: "Heading" }).click();
  await text(page).getByText("plain words").dblclick();
  await page.getByRole("button", { name: "Bold" }).click();
  await save(page);
  expect(saved[0]!.body).toMatch(/^## Title\n\n(\*\*plain\*\* words|plain \*\*words\*\*)\n\n- \[x\] Not done\n$/);
});

test("a table is drawn, and its text can be edited", async ({ page }) => {
  const saved = await open(page, BODY);
  await page.getByRole("cell", { name: "Checks" }).click();
  await expect(page.getByRole("cell", { name: "Checks" })).toHaveCount(0);
  await text(page).getByText("| Checks |20 min|").click();
  await page.keyboard.press("End");
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.type("utes");
  await save(page);
  expect(saved[0]!.body).toBe(BODY.replace("20 min", "20 minutes"));
});

test("Tab leaves the text, and undo takes back what was typed", async ({ page }) => {
  await open(page, "Start\n");
  await text(page).click();
  await page.keyboard.type("Typed ");
  await expect(text(page)).toContainText("Typed");
  await page.keyboard.press("ControlOrMeta+z");
  await expect(text(page)).not.toContainText("Typed");
  await page.keyboard.press("Tab");
  await expect(text(page)).not.toBeFocused();
});

test("leaving with a change asks first", async ({ page }) => {
  await open(page, "Start\n");
  await text(page).click();
  await page.keyboard.type("Typed ");
  const asked: string[] = [];
  page.once("dialog", (dialog) => { asked.push(dialog.message()); void dialog.dismiss(); });
  await page.getByRole("link", { name: "Cancel" }).click();
  expect(asked[0]).toContain("unsaved changes");
  await expect(text(page)).toContainText("Typed");
});

test("Edit keeps the reader's place", async ({ page }) => {
  const long = Array.from({ length: 30 }, (_, at) => `## Part ${at + 1}\n\n${"Some words to read. ".repeat(40)}\n`).join("\n");
  await open(page, long, { at: "engram" });
  const heading = page.getByRole("heading", { name: "Part 18" });
  await heading.evaluate((element) => window.scrollBy(0, element.getBoundingClientRect().top - 200));
  const before = (await heading.boundingBox())!.y;
  await page.getByRole("link", { name: "Edit" }).click();
  await expect(async () => {
    const after = (await text(page).getByText("Part 18", { exact: true }).boundingBox())!.y;
    expect(Math.abs(after - before)).toBeLessThan(16);
  }).toPass();
});

test("without the editor there is a plain text box", async ({ page }) => {
  await page.route("**/liveEditor-*.js", (route) => route.abort());
  const saved = await open(page, "Start\r\nEnd\r\n");
  await expect(page.getByText("The editor could not be loaded")).toBeVisible();
  await page.locator("textarea").fill("Still\npossible\n");
  await save(page);
  expect(saved[0]!.body).toBe("Still\r\npossible\r\n");
});

test("bold leaves out the space a phone selects after a word", async ({ page }) => {
  const saved = await open(page, "One two three\n");
  await text(page).getByText("One two").click();
  await page.keyboard.press("Home");
  for (let step = 0; step < 4; step += 1) await page.keyboard.press("Shift+ArrowRight");
  await page.getByRole("button", { name: "Bold" }).click();
  await save(page);
  expect(saved[0]!.body).toBe("**One** two three\n");
});

test("on a phone nothing makes Safari zoom in, and the buttons stay in view", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 600 });
  await open(page, `${"A line of text.\n\n".repeat(60)}The end\n`);
  for (const field of [text(page), page.getByLabel("Why this change? (optional)"), page.locator(".ed-title"), page.locator(".ed-tag-input")]) {
    const size = await field.evaluate((each) => parseFloat(getComputedStyle(each).fontSize));
    expect(size).toBeGreaterThanOrEqual(16);
  }
  // A keyboard that opens slides the page up without scrolling it.
  await page.evaluate(() => {
    Object.defineProperty(window.visualViewport, "offsetTop", { configurable: true, value: 200 });
    window.visualViewport!.dispatchEvent(new Event("scroll"));
    window.scrollTo(0, 400);
  });
  await expect.poll(async () => Math.round((await page.getByRole("button", { name: "Save", exact: true }).boundingBox())!.y)).toBeGreaterThanOrEqual(200);
  const bold = (await page.getByRole("button", { name: "Bold" }).boundingBox())!;
  expect(bold.y).toBeGreaterThan(240);
  expect(bold.y).toBeLessThan(270);
});

/** Press a button of the toolbar. */
const press = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();

for (const [name, sign] of [["Heading", "## "], ["List", "- "], ["Checklist", "- [ ] "]] as const) {
  test(`after ${name} you type behind the mark`, async ({ page }) => {
    const saved = await open(page, "Start\n");
    await text(page).getByText("Start").click();
    await page.keyboard.press("End");
    await page.keyboard.press("Enter");
    await press(page, name);
    await page.keyboard.type("milk");
    await save(page);
    expect(saved[0]!.body).toBe(`Start\n${sign}milk\n`);
  });
}

test("bold and italic go together, and come off one by one", async ({ page }) => {
  const saved = await open(page, "word\n");
  await text(page).getByText("word").dblclick();
  for (const [button, body] of [
    ["Bold", "**word**\n"], ["Italic", "***word***\n"], ["Bold", "*word*\n"], ["Italic", "word\n"],
  ] as const) {
    await press(page, button);
    await expect(text(page)).toContainText(body.trim());
  }
  await save(page);
  expect(saved[0]!.body).toBe("word\n");
});

test("a link keeps the words you selected as its name", async ({ page }) => {
  const saved = await open(page, "the plan\n");
  await text(page).getByText("the plan").click();
  await page.keyboard.press("Home");
  await page.keyboard.press("Shift+End");
  await press(page, "Link to an engram");
  await page.keyboard.type("prec");
  await page.getByRole("option", { name: /Precision Grid/ }).click();
  await page.keyboard.type("!");
  await save(page);
  expect(saved[0]!.body).toBe("[[grid.md|the plan]]!\n");
});

test("another engram takes the place of the whole link", async ({ page }) => {
  const saved = await open(page, "[[grid.md]] after\n");
  await text(page).getByText("after").click();
  await page.keyboard.press("Home");
  for (let step = 0; step < 2; step += 1) await page.keyboard.press("ArrowRight");
  await page.keyboard.type("inc");
  await page.getByRole("option", { name: /Incident triage/ }).click();
  await save(page);
  expect(saved[0]!.body).toBe("[[team:ops/triage.md]] after\n");
});

test("the cursor never stands in the hidden mark of a checklist", async ({ page }) => {
  const saved = await open(page, "- [ ] milk\n");
  await text(page).getByText("milk").click();
  await page.keyboard.press("End");
  // One step past the "m" jumps over the whole mark, and back.
  for (let step = 0; step < 5; step += 1) await page.keyboard.press("ArrowLeft");
  await page.keyboard.type("x");
  await expect(text(page)).toContainText("x- [ ] milk");
  await page.keyboard.press("Backspace");
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Backspace");
  await save(page);
  expect(saved[0]!.body).toBe("milk\n");
});

test("a box ticked from the keyboard keeps the focus", async ({ page }) => {
  const saved = await open(page, "- [ ] milk\n");
  const box = page.getByRole("checkbox", { name: "milk" });
  await box.focus();
  await page.keyboard.press("Space");
  await expect(box).toBeChecked();
  await expect(box).toBeFocused();
  await page.keyboard.press("Space");
  await expect(box).not.toBeChecked();
  await page.keyboard.press("Space");
  await save(page);
  expect(saved[0]!.body).toBe("- [x] milk\n");
});

test("undo brings mixed line endings back", async ({ page }) => {
  const saved = await open(page, "one\r\ntwo\nthree\r\n");
  await text(page).click();
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.press("Backspace");
  await expect(text(page)).not.toContainText("two");
  await page.keyboard.press("ControlOrMeta+z");
  await expect(text(page)).toContainText("two");
  await save(page);
  expect(saved[0]!.body).toBe("one\r\ntwo\nthree\r\n");
});

test("the cursor stays below the bar on the way up", async ({ page }) => {
  await open(page, Array.from({ length: 80 }, (_, at) => `Line ${at + 1}.\n`).join("\n"));
  await text(page).getByText("Line 1.", { exact: true }).click();
  for (let down = 0; down < 120; down += 1) await page.keyboard.press("ArrowDown");
  for (let up = 0; up < 60; up += 1) await page.keyboard.press("ArrowUp");
  const bar = (await page.getByRole("group", { name: "Formatting" }).boundingBox())!;
  const caret = await page.evaluate(() => {
    const at = getSelection()!.getRangeAt(0);
    return ((at.startContainer instanceof Element ? at.startContainer : at.startContainer.parentElement)!).getBoundingClientRect().top;
  });
  expect(caret).toBeGreaterThanOrEqual(bar.y + bar.height);
});

test("an address between < and > is one link, whatever is in it", async ({ page }) => {
  await open(page, "Start\n\n<https://example.com/![x](https://example.com/p.png)>\n\n<https://example.com/plain>\n");
  await expect(text(page).locator("img:not(.cm-widgetBuffer)")).toHaveCount(0);
  await expect(text(page)).not.toContainText("<https://example.com/plain>");
  await expect(text(page)).toContainText("https://example.com/plain");
});
