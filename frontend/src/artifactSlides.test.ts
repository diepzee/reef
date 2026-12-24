/** Unit tests for splitting `slides` Markdown on `---` dividers. */

import { expect, test } from "bun:test";

import { splitSlides } from "./artifactSlides";

test("splits slides on horizontal rules and trims whitespace", () => {
  const source = "# Slide 1\n\nIntro\n---\n# Slide 2\n\nDetails\n  ---  \n# Slide 3";
  expect(splitSlides(source)).toEqual([
    "# Slide 1\n\nIntro",
    "# Slide 2\n\nDetails",
    "# Slide 3",
  ]);
});

test("ignores --- inside fenced code blocks", () => {
  const source = [
    "# Code",
    "```yaml",
    "---",
    "key: value",
    "---",
    "```",
    "---",
    "# Next",
  ].join("\n");
  expect(splitSlides(source)).toEqual([
    "# Code\n```yaml\n---\nkey: value\n---\n```",
    "# Next",
  ]);
});

test("handles CRLF line endings and single-slide or empty input", () => {
  expect(splitSlides("# One\r\n---\r\n# Two")).toEqual(["# One", "# Two"]);
  expect(splitSlides("")).toEqual([""]);
});

test("Point 12: only exact --- splits (not ----), and empty slides are dropped", () => {
  expect(splitSlides("# One\n\n----\n\nStill slide one\n  ---  \n# Two")).toEqual([
    "# One\n\n----\n\nStill slide one",
    "# Two",
  ]);
  expect(splitSlides("---\n\n# Only\n\n---\n\n---\n")).toEqual(["# Only"]);
});
