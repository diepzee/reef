/** Unit tests for mapping rendered text selections back to artifact source quotes. */

import { expect, test } from "bun:test";

import { MAX_COMMENT_LENGTH, isQuotePresent, matchQuoteInSource } from "./commentQuote";

test("exact substring matches directly in source", () => {
  const source = "Line one\nRent is 900 per month.\nLine three";
  expect(matchQuoteInSource("Rent is 900 per month.", source)).toEqual({
    status: "ok",
    quote: "Rent is 900 per month.",
  });
});

test("maps rendered Markdown selection across formatting, links, and line breaks back to raw source", () => {
  const source = "# Monthly plan\n\nRent is **900** per\nmonth in [Berlin](https://example.com).";
  expect(matchQuoteInSource("Rent is 900 per month in Berlin.", source)).toEqual({
    status: "ok",
    quote: "Rent is **900** per\nmonth in [Berlin](https://example.com).",
  });
  expect(matchQuoteInSource("Monthly plan", source)).toEqual({
    status: "ok",
    quote: "Monthly plan",
  });
});

test("rejects quotes longer than 2,000 characters and unmatched selections", () => {
  const big = "a".repeat(MAX_COMMENT_LENGTH + 10);
  expect(matchQuoteInSource(big, big)).toEqual({ status: "too_long" });
  expect(matchQuoteInSource("not in source", "something else")).toEqual({ status: "none" });
  expect(matchQuoteInSource("   ", "anything")).toEqual({ status: "none" });
});

test("detects when a quoted passage is gone from the shown version", () => {
  expect(isQuotePresent("Rent is 900", "Rent is 900 per month")).toBe(true);
  expect(isQuotePresent("Rent is 900", "Rent is 950 per month")).toBe(false);
  expect(isQuotePresent(null, "anything")).toBe(true);
});
