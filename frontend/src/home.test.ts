/** The words Home makes of what was recorded. */

import { expect, test } from "bun:test";

import { assistantOf, captionOf, dreamtOf, listed, startOfYesterday, whenOf, type Thread } from "./home";

const thread = (...items: [space: string, change: string | null][]): Thread => ({
  client: "claude",
  at: "2026-12-27T13:10:00",
  items: items.map(([space, change], at) => ({ kind: "engram", space, path: `${at}.md`, title: "", change })),
});

test("a conversation says where it was and what it did", () => {
  expect(captionOf(thread(["trip", "new"], ["trip", null], ["trip", null]))).toBe("In trip: changed one thing, read two.");
  expect(captionOf(thread(["trip", null]))).toBe("In trip: read one thing.");
  expect(captionOf(thread(["trip", "changed"], ["home", "new"]))).toBe("In trip and home: changed two things.");
});

test("many spaces and high numbers stay short", () => {
  expect(captionOf(thread(["a", null], ["b", null], ["c", null], ["d", null]))).toBe(
    "In a, b and two more spaces: read four things.",
  );
  expect(captionOf(thread(...Array.from({ length: 20 }, (): [string, null] => ["a", null])))).toBe("In a: read 20 things.");
});

test("an assistant Reef does not know is yours", () => {
  expect(assistantOf(thread())).toBe("Claude");
  expect(assistantOf({ ...thread(), client: null })).toBe("Your assistant");
});

test("a dream says what it did, and nothing Reef does not know", () => {
  expect(dreamtOf({ link: 2, rewrite: 1 })).toBe("rewrote one engram and added two links");
  expect(dreamtOf({ create: 1, unlink: 1, other: 4 })).toBe("wrote one engram and retired one link");
  expect(listed(["a", "b", "c"])).toBe("a, b and c");
});

test("days are those of the reader", () => {
  const now = new Date(2026, 11, 27, 0, 30);
  const at = (...when: [number, number, number, number, number]) => whenOf(new Date(...when).toISOString(), now);
  expect(at(2026, 11, 27, 0, 10)).toStartWith("Today, ");
  expect(at(2026, 11, 26, 23, 50)).toStartWith("Yesterday, ");
  expect(at(2026, 11, 21, 9, 0)).toStartWith("Monday, ");
  expect(at(2026, 11, 20, 9, 0)).toStartWith("20 December, ");
  expect(startOfYesterday(now)).toEqual(new Date(2026, 11, 26));
});
