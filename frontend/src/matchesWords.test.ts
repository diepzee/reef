import { expect, test } from "bun:test";

import { matchesWords } from "./matchesWords";

const chart = { title: "Budget", description: "Spending per month", tags: ["Insurance", "home insurance"] };

test("every word is found in the title, the description or a tag", () => {
  expect(matchesWords(chart, "budget insur month")).toBe(true);
  expect(matchesWords(chart, "budget bicycle")).toBe(false);
  expect(matchesWords(chart, "")).toBe(true);
});

test("a hash asks for exactly that tag", () => {
  expect(matchesWords(chart, "#insurance budget")).toBe(true);
  expect(matchesWords(chart, '#"home insurance"')).toBe(true);
  expect(matchesWords(chart, "#insur")).toBe(false);
  expect(matchesWords(chart, "#budget")).toBe(false);
  expect(matchesWords({ title: "Ticket #345", description: "" }, "#345")).toBe(true);
});
